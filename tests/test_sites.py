"""Offline checks. All public services are replaced by small synthetic records."""

import asyncio
import json
from pathlib import Path
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from test_platform import HEADERS, module, signup
from test_v041 import ready
from backend import (
    assistant,
    policy,
    pubmed_mcp as pm,
    site_results as results,
    structures as st,
)
from backend.public_data import LookupFailure

COLS = """group_PDB type_symbol label_atom_id label_alt_id label_comp_id label_asym_id label_seq_id
Cartn_x Cartn_y Cartn_z occupancy B_iso_or_equiv auth_asym_id auth_seq_id pdbx_PDB_ins_code
pdbx_PDB_model_num pdbx_sifts_xref_db_name pdbx_sifts_xref_db_acc pdbx_sifts_xref_db_num
pdbx_sifts_xref_db_res""".split()


def cif(pred=False):
    name = "AF-P12345-F1" if pred else "1XYZ"
    start = f"data_{name}\n_entry.id {name}\n"
    if pred:
        start += "_ma_target_ref_db_details.db_accession P12345\n_ma_target_ref_db_details.seq_db_align_begin 2\n_ma_target_ref_db_details.seq_db_align_end 2\n_ma_qa_metric.type pLDDT\n"
    return (
        start
        + "loop_\n"
        + "".join("_atom_site." + c + "\n" for c in COLS)
        + (
            "ATOM C CA . ASN AA 1 5 6 7 1 84.5 K 7 B 1 UNP P12345 2 N\n"
            "ATOM N ND2 . ASN AA 1 5 7 8 1 84.5 K 7 B 1 UNP P12345 2 N\n#\n"
        )
    )


INFO = {"accession": "P12345", "site": "N2", "sequence": "MNST"}


def test_author_number_insertion_and_label():
    x = st._parse(cif().encode(), INFO, "1XYZ", "fixture")
    assert x["selected"]["position"] == "7B" and x["selected"]["chain"] == "K"
    assert x["selected"]["labelChain"] == "AA" and x["selected"]["plddt"] is None
    assert x["sidechain"] and x["glycan"] == []
    with pytest.raises(LookupFailure):
        st._parse(cif().encode(), INFO, "1XYZ", "fixture", choice="B:1")


@pytest.mark.parametrize(
    "old,new",
    [
        ("2 N", "7 N"),
        ("ASN", "ASP"),
        (" 1 84.", " 0 84."),
        ("P12345", "P12345-2"),
        (" 1 UNP", " 2 UNP"),
        (" CA ", " CB "),
        ("2 N", "2 D"),
    ],
)
def test_no_false_mapping(old, new):
    with pytest.raises(LookupFailure):
        st._parse(cif().replace(old, new).encode(), INFO, "1XYZ", "fixture")


def test_af_local_and_download(monkeypatch):
    x = st.local_prediction(INFO, cif(True))
    assert (
        x["predicted"]
        and x["selected"]["plddt"] == 84.5
        and x["source"].startswith("Local")
    )
    with pytest.raises(LookupFailure):
        st.local_prediction(INFO, cif(True).replace("P12345", "P33333"))
    with pytest.raises(LookupFailure):
        st.local_prediction(INFO, cif(True).replace("ASN", "ASP"))
    model = dict(
        uniprotAccession="P12345",
        sequenceStart=2,
        sequenceEnd=2,
        sequence="N",
        modelEntityId="AF-P12345-F1",
        cifUrl="https://alphafold.ebi.ac.uk/files/AF-P12345-F1-model_v6.cif",
    )
    monkeypatch.setattr(st, "record", lambda *a: [model])
    monkeypatch.setattr(st, "_download", lambda *a: cif(True).encode())
    assert st.structure(INFO, "AF")["selected"]["position"] == "7B"
    model["cifUrl"] = "https://invalid.example/AF-P12345-F1.cif"
    with pytest.raises(LookupFailure):
        st.structure(INFO, "AF")


def test_run_index_preserves_sg_and_pqe(tmp_path):
    out = tmp_path / "inputs/Branch06_G2_output/tables"
    out.mkdir(parents=True)
    (out / "14_nglycosite_site_groups_significance_limma.csv").write_text(
        "site_group_id,candidate_sites,candidate_motifs,Significant,Significance_metric,Significance_value,Mean_DeltaRm\n"
        "SG1,P12345:N2;P23456:N3,P12345:N2:MNST;P23456:N3:ANNST,True,FDR_BH,0.02,0.15\n"
    )
    rows = results.read_index(tmp_path, "G2")["rows"]
    assert (
        len(rows) == 1
        and rows[0]["ambiguity"]
        and rows[0]["hit"]
        and rows[0]["value"] == "0.02"
    )
    assert rows[0]["delta"] == "0.15" and rows[0]["candidates"][1]["motif"] == "ANNST"
    out = tmp_path / "inputs/Branch02_P2_output/tables"
    out.mkdir(parents=True)
    for group in ["a", "b"]:
        (out / ("11_pqe_significance_" + group + ".csv")).write_text(
            "protein_quantitative_entity_id,pqe_member_accessions,condition_name,significant\nPQE1,P12345;P33333,"
            + group
            + ",False\n"
        )
    rows = results.read_index(tmp_path, "P2")["rows"]
    assert len(rows) == 2 and rows[0]["label"] != rows[1]["label"]
    assert all(not c["site"] for r in rows for c in r["candidates"])


def test_fasta_mismatch_and_isoform(tmp_path, monkeypatch):
    (tmp_path / "inputs").mkdir()
    fasta = tmp_path / "inputs/fasta.fasta"
    fasta.write_text(">sp|P12345|PROTEIN GN=TEST\nMNST\n")
    assert results.reference(tmp_path, "P12345", "N2") == ("MNST", "TEST")
    monkeypatch.setattr(
        st,
        "record",
        lambda *a: {"primaryAccession": "P12345", "sequence": {"value": "MNST"}},
    )
    with pytest.raises(LookupFailure):
        st.protein_info("P12345", "N2", "GNST")
    with pytest.raises(LookupFailure):
        st.protein_info("P12345-2", "N2")
    with pytest.raises(LookupFailure):
        st.protein_info("P12345", "N1")
    with pytest.raises(LookupFailure):
        results.reference(tmp_path, "P12345", "N4")
    fasta.write_text(fasta.read_text() * 2)
    with pytest.raises(LookupFailure):
        results.reference(tmp_path, "P12345", "N2")


def test_pubmed_scopes():
    spec = pm.site_query("EGFR", "N361")
    assert "Asn361" in spec["query"] and "N361" in spec["query"]
    assert "N361" not in pm.site_query("EGFR", "N361", "glycosylation")["query"]
    with pytest.raises(LookupFailure):
        pm.site_query("EGFR OR TP53", "N361")
    with pytest.raises(LookupFailure):
        pm.site_query("EGFR", "N0")
    assert "TP53" in pm.site_query("TP53", "", "protein")["query"]


def fake_ncbi(action, **params):
    if action == "esearch":
        return json.dumps(
            {"esearchresult": {"count": "2", "idlist": ["47", "99"]}}
        ).encode()
    return (
        "<PubmedArticleSet>"
        + "".join(
            f"<PubmedArticle><MedlineCitation><PMID>{n}</PMID><Article><ArticleTitle>Example title</ArticleTitle><Abstract><AbstractText>Test {text}</AbstractText></Abstract></Article></MedlineCitation></PubmedArticle>"
            for n, text in [(47, "Asn-361"), (99, "N3610")]
        )
        + "</PubmedArticleSet>"
    ).encode()


def test_mcp_client_and_metadata(monkeypatch):
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    r = pm.call("search_pubmed", gene="EGFR", site="N361")
    assert r["total"] == 2
    assert [a["siteMention"] for a in r["articles"]] == [True, False]
    assert r["articles"][0]["sameTitle"] == ["99"]
    refs = pm.call("fetch_pubmed", pmids=["47", "123"])
    assert refs["missing"] == ["123"] and len(refs["articles"]) == 1
    monkeypatch.setattr(
        pm, "_request", lambda *a, **kw: b'{"esearchresult":{"count":"0","idlist":[]}}'
    )
    assert pm.call("search_pubmed", gene="TEST", site="N2")["articles"] == []
    monkeypatch.setattr(pm, "_request", lambda *a, **kw: b"<html>Error</html>")
    with pytest.raises(LookupFailure):
        pm.search_pubmed("TEST", "N2")


def test_stdio_mcp():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        spec = StdioServerParameters(
            command=sys.executable,
            args=["-m", "backend.pubmed_mcp"],
            cwd=str(Path(__file__).resolve().parents[1]),
            env={"REFINEDTPP_ONLINE_LOOKUPS": "0"},
        )
        async with stdio_client(spec) as streams, ClientSession(*streams) as c:
            await c.initialize()
            assert {t.name for t in (await c.list_tools()).tools} == {
                "search_pubmed",
                "fetch_pubmed",
            }
            assert (
                await c.call_tool("search_pubmed", {"gene": "EGFR", "site": "N361"})
            ).isError

    asyncio.run(asyncio.wait_for(run(), 30))


def test_agent_bounds(monkeypatch):
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    args = {"gene": "EGFR", "site": "N361"}
    for text in (
        "Do not search PubMed for EGFR N361",
        "查一下 EGFR 的文献",
        "EGFR N361",
        "不要搜索 EGFR N361 的论文",
    ):
        with pytest.raises(LookupFailure):
            pm.agent_search(text, args)
    assert pm.agent_search("查询 EGFR N361 的文献", args)["total"] == 2
    assert "search_pubmed" in {t["name"] for t in assistant.specification(True)[0]}
    with pytest.raises(ValueError):
        policy.validate_tool("search_pubmed", dict(**args, url="bad"))
    monkeypatch.setenv("REFINEDTPP_ONLINE_LOOKUPS", "0")
    with pytest.raises(LookupFailure):
        pm.call("search_pubmed", **args)


def test_api_scope_and_local_command(ready, monkeypatch):
    client, tid, rid, folder, table, _ = ready
    path = f"/api/runs/{rid}/site-index"
    assert client.get(path).status_code == 200
    monkeypatch.setattr(pm, "_request", fake_ncbi)
    assert (
        client.post(
            "/api/literature/search", json={"gene": "EGFR", "site": "N361"}
        ).status_code
        == 403
    )
    response = client.post(
        f"/api/tasks/{tid}/chat",
        headers=HEADERS,
        json={"text": "/pubmed EGFR N361", "run_id": rid},
    )
    assert response.status_code == 200 and "PMID 47" in response.json()["content"]
    assert not (folder / "literature").exists()
    client.post("/api/logout", headers=HEADERS)
    assert client.get(path).status_code == 401
    signup(client, "sites-" + uuid.uuid4().hex[:8])
    assert client.get(path).status_code == 404
    assert (
        client.post(
            "/api/sites/protein",
            headers=HEADERS,
            json={**{"accession": "P12345", "site": "N2"}, "run_id": rid},
        ).status_code
        == 404
    )
