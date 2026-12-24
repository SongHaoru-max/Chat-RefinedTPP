import pytest
from backend import assistant, pubmed_mcp as pm, public_data, workbench as wb
from test_platform import HEADERS
from test_v041 import ready
from test_sites import fake_ncbi


def test_protein_scopes_and_status(ready, monkeypatch):
    c, tid, rid, folder, table, _ = ready
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    assert pm.call("search_pubmed", gene="GAPDH", scope="thermal")["total"] == 2
    assert (
        c.post(
            "/api/literature/search",
            headers=HEADERS,
            json=dict(run_id=rid, gene="GAPDH", scope="protein"),
        ).status_code
        == 200
    )
    assert (
        c.post(
            "/api/literature/search",
            headers=HEADERS,
            json=dict(run_id=rid, gene="EGFR", site="N361"),
        ).status_code
        == 422
    )
    assert "thermal stability" in pm.site_query("GAPDH", "", "thermal")["query"]
    assert "PMID 47" in pm.command("/pubmed GAPDH protein")
    assert "PMID 47" in pm.command("/pubmed GAPDH")
    assert "[PMID 47](https://pubmed.ncbi.nlm.nih.gov/47/)" in pm.command("/pubmed GAPDH thermal")
    assert (
        pm.agent_search("查询 GAPDH 蛋白的文献", {"gene": "GAPDH", "site": ""})["total"]
        == 2
    )
    with pytest.raises(ValueError):
        pm.agent_search("不要查询 GAPDH 蛋白的文献", {"gene": "GAPDH", "site": ""})
    assert (
        c.post("/api/citations/47/abstract", headers=HEADERS).json()["abstract"]
        == "Test Asn-361"
    )
    chat = f"/api/tasks/{tid}/chat"
    req = {"text": "/pubmed GAPDH thermal", "run_id": rid}
    monkeypatch.setenv("REFINEDTPP_ONLINE_LOOKUPS", "0")
    assert c.post(chat, headers=HEADERS, json=req).status_code == 422
    assert c.get(f"/api/tasks/{tid}").json()["activity"][rid]["status"] == "failed"
    monkeypatch.setenv("REFINEDTPP_ONLINE_LOOKUPS", "1")
    assert c.post(chat, headers=HEADERS, json=req).status_code == 200
    assert c.get(f"/api/tasks/{tid}").json()["activity"][rid]["status"] == "completed"


def test_draft_conflict_and_ownership(ready, monkeypatch):
    c, tid, rid, folder, table, add = ready
    url = f"/api/runs/{rid}/notebook"
    before = table.read_bytes()
    assert c.get(url).json()["revision"] == 0
    payload = {"revision": 0, "content": {"title": "中文", "pins": []}}
    assert c.post(url, json=payload).status_code == 403
    assert c.post(url, headers=HEADERS, json=payload).json()["revision"] == 1
    assert c.post(url, headers=HEADERS, json=payload).status_code == 409
    assert c.get(url).json()["content"] == payload["content"]
    assert c.get(url.replace(rid, add()[0])).json()["content"] is None
    assert table.read_bytes() == before
    c.post("/api/logout", headers=HEADERS)
    assert c.get(url).status_code == 401


def test_single_turn_selection(ready, monkeypatch):
    c, tid, rid, folder, table, add = ready
    table.write_text(
        "protein_quantitative_entity_id,representative_uniprot_id,mean_delta_rm,p_value,significant\nPQE7,P04406,0.1,0.52,False\n"
    )
    uid = c.get("/api/me").json()["id"]
    url = f"/api/tasks/{tid}/chat"
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    refs = c.post(
        "/api/literature/search",
        headers=HEADERS,
        json=dict(
            gene="GAPDH", scope="protein", site="", run_id=rid, accession="P04406"
        ),
    ).json()
    sel = dict(
        run=rid,
        table=table.name,
        row="PQE7",
        line=2,
        accession="P04406",
        site="",
        literature=refs["receipt"],
        pmids=["47"],
    )

    def ask(**update):
        return c.post(
            url,
            headers=HEADERS,
            json=dict(
                run_id=rid, selection={**sel, **update}, text="Summarize this record"
            ),
        )

    assert "PMID 47" in ask().json()["content"]
    assert ask(accession="P12345").status_code == 422
    assert ask(pmids=["911"]).status_code == 422
    assert ask(site="N12").status_code == 422
    assert ask(run=add()[0]).status_code == 409
    assert ask(delta="4.5").status_code == 422
    assert (
        ask(
            literature=wb.receipt(uid + "x", rid, ("P04406", ""), "literature", {})
        ).status_code
        == 409
    )
    monkeypatch.setattr(assistant, "available", lambda: True)

    def respond(history, text, ctx, actions=None, emit=None):
        assert not history and actions is None
        assert ctx["selected_evidence"]["delta"] == "0.1"
        assert all(
            k not in str(ctx)
            for k in ("sequence", "abstract", "config", "Test Asn-361")
        )
        return "Bounded.", []

    monkeypatch.setattr(assistant, "respond", respond)
    assert "Bounded." not in ask().text
    assert "Bounded." in ask(model=True).text
    from backend import app

    assert c.get(f"/api/tasks/{tid}").json()["messages"][-1]["role"] == "assistant"
    assert not app.query(
        "SELECT id FROM messages WHERE task_id=? AND role IN ('user','assistant') AND content IN (?,?)",
        (tid, "Bounded.", "Summarize this record"),
    )


def test_services_opt_in(ready, monkeypatch):
    c, *_ = ready
    monkeypatch.setenv("REFINEDTPP_ONLINE_LOOKUPS", "0")
    assert c.post("/api/workbench/services", headers=HEADERS).json() == {
        "enabled": False,
        "services": [],
    }
    monkeypatch.setenv("REFINEDTPP_ONLINE_LOOKUPS", "1")
    monkeypatch.setattr(wb, "_last", None)
    monkeypatch.setattr(public_data, "fetch", lambda *a, **k: b"{}")
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    result = c.post("/api/workbench/services", headers=HEADERS).json()["services"]
    assert len(result) == 4 and [i["name"] for i in result if i["ok"]] == ["PubMed"]


def test_poll_ignores_temporary_and_replaced_figures(ready, monkeypatch):
    from pathlib import Path

    c, tid, rid, folder, *_ = ready
    staged = folder / "publication_figures"
    staged.mkdir(exist_ok=True)
    (staged / "a.pdf.tmp").write_bytes(b"pending")
    finished = staged / "b.pdf"
    finished.write_bytes(b"finished")
    replaced = staged / "old.pdf"
    replaced.write_bytes(b"retired")
    original = Path.stat

    def moved(path, *a, **kw):
        if path == replaced:
            raise FileNotFoundError
        return original(path, *a, **kw)

    monkeypatch.setattr(Path, "stat", moved)
    data = c.get("/api/runs/" + rid).json()
    assert [
        f for f in data["artifacts"] if f["path"].startswith("publication_figures/")
    ] == [{"path": "publication_figures/b.pdf", "size": 8}]
