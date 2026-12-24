"""Run-scoped notes and one-turn, read-only evidence. No browser-supplied result values."""

import json
import re
import secrets
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import public_data, site_results, pubmed_mcp

# Store only bounded metadata in memory. Never put sequences, abstracts or coordinates in chat.
_tickets = OrderedDict()
_lock = threading.Lock()


def receipt(uid, rid, identity, category, data):
    token = secrets.token_urlsafe(24)
    with _lock:
        _tickets[token] = (time.monotonic(), uid, rid, identity, category, data)
        while len(_tickets) > 512:
            _tickets.popitem(last=False)
    return token


def verified(token, uid, rid, identity, category):
    with _lock:
        entry = _tickets.get(token)
    if (
        not entry
        or time.monotonic() - entry[0] > 3600
        or entry[1:5] != (uid, rid, identity, category)
    ):
        raise HTTPException(
            409, "Evidence expired or changed. Refresh the selection and reattach it."
        )
    return entry[5]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: str = Field(min_length=1, max_length=64)
    table: str = Field(max_length=300)
    line: int = Field(ge=2)
    row: str = Field(max_length=100)
    accession: str = Field(pattern="^" + public_data.ACCESSION + "$")
    site: str = Field(default="", pattern="^(?:" + public_data.RESIDUE + ")?$")
    structure: str = Field(default="", max_length=64)
    literature: str = Field(default="", max_length=64)
    pmids: list[str] = Field(default_factory=list, max_length=8)
    model: bool = False


def resolve(sel, uid, run, branch, folder):
    if branch == "P2" and (sel.site or sel.structure):
        raise HTTPException(422, "P2 selections are protein comparisons only.")
    if run["id"] != sel.run or run["analysis_status"] != "succeeded":
        raise HTTPException(409, "Select the same completed run again.")
    try:
        rows = site_results.read_index(folder, branch)["rows"]
    except (OSError, ValueError):
        raise HTTPException(
            422, "Cannot verify this comparison against its original table."
        ) from None
    row = next(
        (
            r
            for r in rows
            if (r["table"], r["line"], r["id"]) == (sel.table, sel.line, sel.row)
        ),
        None,
    )
    if not row or not any(
        c["accession"] == sel.accession and (branch == "P2" or c["site"] == sel.site)
        for c in row["candidates"]
    ):
        raise HTTPException(422, "The selected member is not in this result.")
    out = {
        k: row[k]
        for k in (
            "table",
            "id",
            "line",
            "label",
            "delta",
            "metric",
            "value",
            "hit",
            "ambiguity",
        )
    }
    out.update(
        branch=branch,
        run=sel.run,
        accession=sel.accession,
        site=sel.site,
        members=len(row["candidates"]),
        unit="Site Group" if branch == "G2" else "PQE contrast (protein level)",
    )
    identity = (sel.accession, sel.site)
    if sel.structure:
        out["structure"] = verified(sel.structure, uid, sel.run, identity, "structure")
    if sel.literature:
        refs = verified(sel.literature, uid, sel.run, identity, "literature")
        chosen = [a for a in refs["articles"] if a["pmid"] in sel.pmids]
        if not chosen or len(chosen) != len(sel.pmids):
            raise HTTPException(422, "Re-select the citations for this search.")
        out["search"] = {**refs, "articles": chosen}
    elif sel.pmids:
        raise HTTPException(422, "Citations need a verified search.")
    return out


def describe(d, zh=False):
    unit = (
        d["unit"]
        if not zh
        else ("位点组" if d["branch"] == "G2" else "PQE 蛋白水平对比")
    )
    status = (
        ("显著" if d["hit"] else "未显著")
        if zh
        else ("significant" if d["hit"] else "not significant")
    )
    safe = lambda s: re.sub(r"[^a-zA-Z0-9_. +\-\u4e00-\u9fff]", "", str(s))[:140]

    def number(v):
        try:
            return f"{float(v):.4g}"
        except (TypeError, ValueError):
            return safe(v) or "—"

    metric = {
        "p_value": "Nominal P",
        "adj_p_value": "Adjusted P",
        "q_value": "q value",
    }.get(d["metric"], safe(d["metric"]))
    items = [
        f"{unit} · {safe(d['id'])} · {safe(d['label'])} · {d['accession']} {d['site']}",
        f"Mean ΔRm {number(d['delta'])} · {metric} {number(d['value'])} · {status}",
    ]
    if d["members"] > 1 or d["ambiguity"]:
        items.append(
            "组内候选共享同一检验，无法据此确定具体成员。"
            if zh
            else "Group-level test. Member attribution is unresolved."
        )
    if s := d.get("structure"):
        items.append(
            f"{s['id']} · {s['chain']} · {s['residue']} {s['position']}"
            + (
                f" · predicted · pLDDT {s['plddt']}"
                if s["predicted"]
                else " · experimental"
            )
        )
    if s := d.get("search"):
        items.append(
            s["gene"]
            + " · "
            + s["scope"]
            + " · "
            + ", ".join(
                "PMID " + a["pmid"] + (" (retracted)" if a["retracted"] else "")
                for a in s["articles"]
            )
        )
        items.append(
            "文献匹配和结构覆盖不能证明结合或因果关系。"
            if zh
            else "Search matches and coordinate coverage do not establish binding or causality."
        )
    items.append(f"{d['run'][:8]} · {safe(d['table'])} · row {d['line']}")
    return "\n\n".join(items)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    content: dict


SERVICES = {
    "UniProt": (
        "https://rest.uniprot.org/uniprotkb/P00533.json",
        lambda x: x.get("primaryAccession") == "P00533",
    ),
    "PDBe": (
        "https://www.ebi.ac.uk/pdbe/api/pdb/entry/summary/1ivo",
        lambda x: bool(x.get("1ivo")),
    ),
    "AlphaFold DB": (
        "https://alphafold.ebi.ac.uk/api/prediction/P01116",
        lambda x: bool(x and x[0].get("entryId")),
    ),
    "PubMed": (None, lambda x: "esearchresult" in x),
}
_probe_lock = threading.Lock()
_last = None


def probe(name):
    url, test = SERVICES[name]
    start = time.monotonic()
    try:
        raw = (
            public_data.fetch(url, name, limit=2500000)
            if url
            else pubmed_mcp._request("esearch", term="EGFR", retmode="json", retmax=1)
        )
        if not test(public_data.decode(raw, name)):
            raise ValueError()
        error = ""
    except public_data.LookupFailure as exc:
        error = str(exc)
    except Exception:
        error = "Unexpected metadata response."
    return dict(
        name=name,
        ok=not error,
        error=error,
        ms=round(1000 * (time.monotonic() - start)),
    )


def install(app, current_user, own_run, connect):
    def ensure(rid, user):
        run = own_run(rid, user)
        if run["analysis_status"] != "succeeded":
            raise HTTPException(409, "Complete the analysis first.")

    @app.get("/api/runs/{rid}/notebook")
    def load(rid: str, user=Depends(current_user)):
        ensure(rid, user)
        with connect() as db:
            row = db.execute(
                "SELECT revision,content FROM workbench_notes WHERE run_id=?", (rid,)
            ).fetchone()
        return (
            {"revision": row[0], "content": json.loads(row[1])}
            if row
            else {"revision": 0, "content": None}
        )

    @app.post("/api/runs/{rid}/notebook")
    def save(rid: str, draft: Draft, user=Depends(current_user)):
        ensure(rid, user)
        payload = json.dumps(draft.content, ensure_ascii=False)
        if len(payload.encode()) > 12000000:
            raise HTTPException(
                413, "Draft exceeds 12 MB. Remove some structure images."
            )
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT revision FROM workbench_notes WHERE run_id=?", (rid,)
            ).fetchone()
            if (row[0] if row else 0) != draft.revision:
                raise HTTPException(
                    409, "A newer draft exists. Export this copy, then reopen the task."
                )
            from .draft_assist import retain_sources
            retain_sources(db, rid, user["id"], draft.content)
            db.execute(
                "INSERT OR REPLACE INTO workbench_notes(run_id,revision,content) VALUES (?,?,?)",
                (rid, draft.revision + 1, payload),
            )
        return {"revision": draft.revision + 1}

    @app.post("/api/workbench/services")
    def services(user=Depends(current_user)):
        global _last
        if not public_data.enabled():
            return dict(enabled=False, services=[])
        with _probe_lock:
            if not _last or time.monotonic() - _last[0] > 60:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    checks = list(pool.map(probe, SERVICES))
                _last = (
                    time.monotonic(),
                    dict(
                        enabled=True,
                        services=checks,
                        checked=datetime.now(UTC).isoformat(timespec="seconds"),
                    ),
                )
            return _last[1]
