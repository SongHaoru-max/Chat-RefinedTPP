"""Read-only PubMed MCP. 'python -m backend.pubmed_mcp' serves stdio."""

from __future__ import annotations

import asyncio
import os
import re
import time
from datetime import UTC, datetime
from threading import Lock
from typing import Any, Literal
from urllib.parse import urlencode

from defusedxml import ElementTree as ET

from .public_data import GENE, RESIDUE, LookupFailure, check_online, decode, fetch

AAS = dict(
    zip(
        "ACDEFGHIKLMNPQRSTVWY",
        "Ala Cys Asp Glu Phe Gly His Ile Lys Leu Met Asn Pro Gln Arg Ser Thr Val Trp Tyr".split(),
    )
)
SCOPES = ("site", "glycosylation", "protein", "thermal", "function")
LOCK = Lock()
_last_request = 0.0


def site_query(gene, site, scope="site"):
    gene, site = gene.strip(), site.strip().upper()
    if not re.fullmatch(GENE, gene) or gene.upper() in ("AND", "OR", "NOT"):
        raise LookupFailure("Enter one gene symbol or accession, e.g. EGFR.")
    if (
        scope not in SCOPES
        or (site or scope == "site")
        and not re.fullmatch(RESIDUE, site)
    ):
        raise LookupFailure("Check the search scope and site, e.g. N361.")
    term = f'"{gene}"[Title/Abstract]'
    if scope == "site":
        a, num = site[0], site[1:]
        names = [site, AAS[a] + num, AAS[a] + "-" + num, AAS[a] + " " + num]
        term += " AND (" + " OR ".join(f'"{s}"[Title/Abstract]' for s in names) + ")"
    elif scope == "function":
        term += " AND (function[Title/Abstract] OR mechanism[Title/Abstract] OR regulation[Title/Abstract] OR interaction[Title/Abstract])"
    elif scope == "thermal":
        term += ' AND ("thermal stability"[Title/Abstract] OR "thermal proteome profiling"[Title/Abstract] OR "CETSA"[Title/Abstract] OR "thermal shift"[Title/Abstract])'
    elif scope == "glycosylation":
        term += " AND (glycosylation[Title/Abstract] OR glycosylated[Title/Abstract] OR glycoproteomics[Title/Abstract])"
    return {
        "query": term,
        "scope": scope,
        "url": "https://pubmed.ncbi.nlm.nih.gov/?" + urlencode({"term": term}),
    }


def _request(action, **params):
    global _last_request
    check_online()
    params.update(db="pubmed", tool="ChatRefinedTPP")
    for key in ("email", "api_key"):
        if os.getenv("NCBI_" + key.upper(), "").strip():
            params[key] = os.environ["NCBI_" + key.upper()].strip()
    url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/{action}.fcgi?" + urlencode(
        params
    )
    # One installation process. Stay below three requests/sec even with a key.
    with LOCK:
        time.sleep(max(0, 0.38 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
        return fetch(url, "NCBI PubMed", limit=4_000_000)


def _text(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _citations(raw, ids, site=""):
    try:
        root = ET.fromstring(raw)
    except Exception:
        raise LookupFailure(
            "PubMed returned unreadable XML. Try again later."
        ) from None
    if root.tag != "PubmedArticleSet" or root.find(".//ERROR") is not None:
        raise LookupFailure("PubMed could not retrieve the selected records.")
    articles = {}
    for data in root.findall("PubmedArticle"):
        ident = data.findtext("MedlineCitation/PMID", "")
        if ident not in ids:
            continue
        article = data.find("MedlineCitation/Article")
        if article is None:
            continue
        title = _text(article.find("ArticleTitle"))
        abstract = " ".join(_text(t) for t in article.findall("Abstract/AbstractText"))
        date = (
            article.findtext("Journal/JournalIssue/PubDate/Year")
            or article.findtext("Journal/JournalIssue/PubDate/MedlineDate", "")[:4]
        )
        doi = data.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='doi']", "")
        mention = False
        if site:
            pattern = rf"(?<![A-Za-z0-9])(?:{site[0]}|{AAS[site[0]]})[\s-]*{site[1:]}(?![A-Za-z0-9])"
            mention = bool(re.search(pattern, title + " " + abstract, re.I))
        articles[ident] = dict(
            pmid=ident,
            title=title[:500],
            year=date,
            journal=article.findtext("Journal/ISOAbbreviation", ""),
            doi=doi[:160],
            authors=[
                (
                    _text(a.find("CollectiveName"))
                    or ", ".join(
                        filter(
                            None,
                            (
                                _text(a.find("LastName")),
                                _text(a.find("ForeName")) or _text(a.find("Initials")),
                            ),
                        )
                    )
                )[:180]
                for a in article.findall("AuthorList/Author")[:100]
            ],
            url=f"https://pubmed.ncbi.nlm.nih.gov/{ident}/",
            siteMention=mention,
            hasAbstract=bool(abstract),
            retracted=any(
                "Retracted Publication" in _text(v)
                for v in article.findall("PublicationTypeList/PublicationType")
            ),
        )
    for a in articles.values():

        def title_key(title):
            return re.sub(r"[^a-z0-9]", "", title.lower())

        a["sameTitle"] = [
            b["pmid"]
            for b in articles.values()
            if a["title"]
            and b is not a
            and title_key(b["title"]) == title_key(a["title"])
        ]
    return [articles[n] for n in ids if n in articles]


def _retrieve(ids, site=""):
    if (
        not ids
        or len(ids) > 10
        or not all(re.fullmatch("[1-9][0-9]{0,8}", s) for s in ids)
    ):
        raise LookupFailure("Provide one to ten numeric PubMed IDs.")
    articles = _citations(
        _request("efetch", id=",".join(ids), retmode="xml"), ids, site
    )
    return {
        "articles": articles,
        "missing": [n for n in ids if not any(a["pmid"] == n for a in articles)],
        "retrieved": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def search_pubmed(
    gene: str,
    site: str = "",
    scope: Literal["site", "glycosylation", "protein", "thermal", "function"] = "site",
    limit: int = 5,
) -> dict[str, Any]:
    """Search by gene with protein, function or thermal scope (no site needed), or by gene and residue for site scope. Mentions need review."""
    result = site_query(gene, site, scope)
    if not 1 <= limit <= 10:
        raise LookupFailure("Choose 1–10 records.")
    doc = decode(
        _request(
            "esearch",
            term=result["query"],
            retmode="json",
            retmax=limit,
            sort="relevance",
        ),
        "PubMed",
    )
    data = doc.get("esearchresult", {})
    if (
        doc.get("error")
        or data.get("ERROR")
        or not str(data.get("count", "")).isdigit()
        or not isinstance(data.get("idlist"), list)
    ):
        raise LookupFailure("PubMed did not return a valid search. Try again later.")
    count = int(data["count"])
    ids = data["idlist"][:limit]
    if count and not ids:
        raise LookupFailure(
            "PubMed returned no identifiers for this search. Please retry."
        )
    refs = (
        _retrieve(ids, site.strip().upper())
        if ids
        else {
            "articles": [],
            "missing": [],
            "retrieved": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    return {
        **result,
        **refs,
        "total": count,
        "warnings": data.get("warninglist") or data.get("errorlist") or {},
        "interpretation": "Title/abstract mentions only. Other numbering systems, species and indirect evidence require manual review."
        if site
        else "Check the protein, species and experimental conditions. Search matches alone do not establish the mechanism of a thermal shift.",
    }


def fetch_pubmed(pmids: list[str]) -> dict[str, Any]:
    """Retrieve citation metadata by PMID, preserving order. No full text or abstract is returned."""
    return _retrieve(list(dict.fromkeys(pmids)))


def abstract(pmid):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", pmid):
        raise LookupFailure("Invalid PMID.")
    raw = _request("efetch", id=pmid, retmode="xml")
    try:
        records = ET.fromstring(raw).findall("PubmedArticle/MedlineCitation")
        rec = next(x for x in records if x.findtext("PMID") == pmid)
    except Exception:
        raise LookupFailure("Could not verify this PubMed record.") from None
    parts = [
        (a.get("Label", "") + " " + _text(a)).strip()
        for a in rec.findall("Article/Abstract/AbstractText")
    ]
    return {
        "abstract": "\n".join(parts)[:16000],
        "rights": _text(rec.find("Article/Abstract/CopyrightInformation"))[:500],
    }


def server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("Chat-RefinedTPP PubMed", log_level="WARNING")
    mcp.tool()(search_pubmed)
    mcp.tool()(fetch_pubmed)
    return mcp


async def _call(name, args):
    from mcp.shared.memory import create_connected_server_and_client_session

    async with create_connected_server_and_client_session(server()) as client:
        reply = await client.call_tool(name, args)
    if reply.isError:
        raise LookupFailure(
            "PubMed lookup failed. Check your connection or retry at PubMed."
        )
    if reply.structuredContent is None:
        raise LookupFailure("PubMed MCP returned no structured data.")
    return reply.structuredContent


def call(name, **args):
    check_online()
    if name not in {"search_pubmed", "fetch_pubmed"}:
        raise LookupFailure("Unknown MCP tool.")
    if name == "search_pubmed":
        site_query(args["gene"], args.get("site", ""), args.get("scope", "site"))
    try:
        return asyncio.run(_call(name, args))
    except LookupFailure:
        raise
    except Exception:
        raise LookupFailure(
            "The PubMed MCP session failed. Check dependencies and retry."
        ) from None


def agent_search(text, args):
    """Require explicit identifiers in this user message, never in a model-supplied document."""
    denied = re.search(
        r"不要|不用|无需|先别|暂不|不查|别搜|do not|don.t|without|no (?:search|lookup)",
        text,
        re.I,
    )
    requested = re.search(
        r"(?:查|搜|检索|找).{0,45}(?:文献|论文|pubmed)|pubmed.{0,15}(?:查|搜|检索)|(?:search|look up|find|query).{0,45}(?:papers|pubmed|literature|references)",
        text,
        re.I,
    )
    if not args.get("site"):
        named = re.search(r"(?:蛋白|基因|protein|gene|background|背景)", text, re.I)
        if (
            not requested
            or denied
            or not named
            or not re.fullmatch(GENE, args.get("gene", ""))
            or not re.search(
                r"(?<![a-z0-9_.-])" + re.escape(args["gene"]) + r"(?![a-z0-9_-])",
                text,
                re.I,
            )
        ):
            raise LookupFailure("Ask for a named protein background search explicitly.")
        return call("search_pubmed", gene=args["gene"], site="", scope="protein")
    if (
        not requested
        or denied
        or not all(
            re.search(
                r"(?<![a-z0-9_.-])" + re.escape(args[k]) + r"(?![a-z0-9_-])", text, re.I
            )
            for k in ("gene", "site")
        )
    ):
        raise LookupFailure(
            "Ask explicitly to search PubMed with the gene and site in your message, e.g. Search PubMed for EGFR N361."
        )
    return call("search_pubmed", gene=args["gene"], site=args["site"], scope="site")


def command(text, strict=False):
    parts = text.strip().split()
    hint = "Use /pubmed EGFR protein, /pubmed EGFR thermal or /pubmed EGFR N361."
    if len(parts) not in (2, 3, 4):
        if strict:
            raise LookupFailure(hint)
        return hint
    broad = len(parts) == 2 or (len(parts) == 3 and parts[2] in SCOPES[1:])
    scope = (
        ("protein" if len(parts) == 2 else parts[-1])
        if broad or len(parts) == 4
        else "site"
    )
    if scope not in SCOPES:
        if strict:
            raise LookupFailure(hint)
        return hint
    try:
        r = call(
            "search_pubmed", gene=parts[1], site="" if broad else parts[2], scope=scope
        )
    except LookupFailure as exc:
        if strict:
            raise
        return str(exc)
    lines = [
        f"PubMed · {r['scope']} · {r['total']} records · {r['retrieved']}",
        r["query"],
    ]
    for a in r["articles"]:
        label = ("Retracted · " if a["retracted"] else "") + (
            "site text found" if a["siteMention"] else "site text unverified"
        )
        if r["scope"] != "site":
            label = ("Retracted · " if a["retracted"] else "") + "protein background"
        clean = re.sub(r"[<>*\\\[\]()]", " ", a["title"])
        lines.append(f"- [PMID {a['pmid']}]({a['url']}) · {a['year']} · {clean} ({label})")
    if any(a.get("sameTitle") for a in r["articles"]):
        lines.append("Matching titles may indicate multiple versions of one study.")
    if not r["total"]:
        lines.append(
            "No matching records. Try a different gene alias or a broader scope."
        )
    lines.append(r["interpretation"])
    return "\n\n".join(lines)


if __name__ == "__main__":
    from .settings import load_local_settings

    load_local_settings()
    server().run(transport="stdio")
