"""Local acceptance of the two explicit consent steps. No provider credentials or web needed."""
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from backend import assistant, draft_assist as ai, pubmed_mcp, site_results, workbench
from test_platform import HEADERS, module, signup
from test_sites import fake_ncbi
from test_v041 import ready


@pytest.fixture
def provider(monkeypatch):
    state = {"calls": [], "reply": None, "error": False}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["calls"].append((self.path, body))
            if state["error"]:
                self.send_error(429, "test secret")
                return
            chat = self.path.endswith("/chat/completions")
            evidence = json.loads(body["messages" if chat else "input"][-1]["content"])
            answer = state["reply"] or json.dumps({k: "Preserve the group level interpretation."
                                                    for k in evidence["targets"]})
            res = ({"choices": [{"message": {"content": answer}, "finish_reason": "stop"}]} if chat
                   else {"status": "completed", "output": [{"type": "message",
                         "content": [{"type": "output_text", "text": answer}]}]})
            buf = json.dumps(res).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(buf)))
            self.end_headers()
            self.wfile.write(buf)

        def log_message(self, *args):
            pass

    svc = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=svc.serve_forever, daemon=True)
    thread.start()
    for k, v in {"OPENAI_BASE_URL": f"http://127.0.0.1:{svc.server_port}/v1",
                 "OPENAI_API_KEY": "local-test-only", "OPENAI_MODEL": "review-test",
                 "REFINEDTPP_ENABLE_LLM": "1", "REFINEDTPP_MODEL_PROTOCOL": "responses"}.items():
        monkeypatch.setenv(k, v)
    try:
        yield state
    finally:
        svc.shutdown()
        thread.join(timeout=3)
        svc.server_close()


def fixture(ready, branch="P2"):
    c, tid, rid, folder, table, _ = ready
    if branch == "P2":
        table.write_text("protein_quantitative_entity_id,pqe_member_accessions,condition_name,mean_delta_rm,p_value,significant\n"
                         "PQE7,P04406;P00533,Treatment A,0.03,0.52,False\n"
                         "PQE8,P01308,excluded_condition,0.20,0.001,True\n")
        site, acc = "", "P04406"
    else:
        module.write("UPDATE tasks SET branch='G2' WHERE id=?", (tid,))
        table = folder / "inputs/Branch06_G2_output/tables/14_nglycosite_site_groups_significance_limma.csv"
        table.parent.mkdir(parents=True)
        table.write_text("site_group_id,canonical_pqe_id,candidate_sites,Significant,Significance_metric,Significance_value,Mean_DeltaRm\n"
                         "SG000238,PQE004628,P00533:N361;P00533:N128,False,FDR_BH,0.3424,0.03251\n")
        site, acc = "N361", "P00533"
    (folder / "summary.json").write_text(json.dumps({"counts": {"protein_groups": 12, "tested_site_groups": 17},
                                                     "statistical_route": "limma"}))
    row = site_results.read_index(folder, branch)["rows"][-1]
    pin = dict(row=row, site=site, accession=acc, refs=[], included=True, note="private-note",
               image="private-image", tickets={})
    return c, f"/api/runs/{rid}/notebook", dict(lang="en", title="private-title", pins=[pin]), table


def post(c, url, **kwargs):
    return c.post(url, headers=HEADERS, json=kwargs)


def prepare(c, url, target="full", revision=1, **kwargs):
    r = post(c, url + "/assist/preview", revision=revision, target=target, **kwargs)
    assert r.status_code == 200, r.text
    return r.json()


def generate(c, url, p):
    return post(c, url + "/assist/generate", token=p["token"])


@pytest.mark.parametrize("mode", ["responses", "chat"])
def test_consent_and_no_leaks(ready, provider, monkeypatch, mode):
    monkeypatch.setenv("REFINEDTPP_MODEL_PROTOCOL", mode)
    c, url, draft, table = fixture(ready)
    draft["pins"].append({"included": False, "note": "excluded_secret"})
    before = table.read_bytes()
    assert post(c, url, revision=0, content=draft).status_code == 200
    p = prepare(c, url)
    assert p["provider"]["host"] == "127.0.0.1" and not provider["calls"]
    assert not p["evidence"]["rows"]["result:0"]["hit"]
    assert p["evidence"]["rows"]["result:0"]["members"] == 2
    assert set(p["evidence"]["targets"]) == {"result:0", "summary", "discussion"}
    r = generate(c, url, p)
    assert r.status_code == 200 and len(r.json()["suggestions"]) == 3
    path, body = provider["calls"][0]
    assert "tools" not in body and path == ("/v1/responses" if mode == "responses" else "/v1/chat/completions")
    assert all(x not in json.dumps(body) for x in ["private-", "local-test-only", "excluded_", "P01308"])
    assert json.loads(body.get("input", body.get("messages"))[-1]["content"]) == p["evidence"]
    assert generate(c, url, p).status_code == 409 and len(provider["calls"]) == 1
    assert c.get(url).json()["content"] == draft and table.read_bytes() == before


def test_selected_g2_literature_mapping_and_restart(ready, provider, monkeypatch):
    c, url, draft, _ = fixture(ready, "G2")
    rid, folder = ready[2:4]
    uid = c.get("/api/me").json()["id"]
    pin = draft["pins"][0]
    st = dict(id="1IVO", predicted=False, sha256="checked",
              selected=dict(chain="A", residue="ASN", position="337", key="A:337", plddt=None))
    ticket = workbench.receipt(uid, rid, ("P00533", "N361"), "structure",
            dict(id="1IVO", predicted=False, sha256="checked", glycan=["NAG"], **st["selected"]))
    monkeypatch.setattr(pubmed_mcp, "_request", fake_ncbi)
    res = post(c, "/api/literature/search", gene="EGFR", accession="P00533", site="N361", run_id=rid).json()
    pin.update(structure=st, refs=res["articles"][:1], tickets=dict(structure=ticket, literature=res["receipt"]))
    (folder / "previews").mkdir()
    (folder / "previews/plot.png").write_bytes(b"private-image")
    draft.update(figures=["plot.png"], lang="zh")
    assert post(c, url, revision=0, content=draft).status_code == 200
    with workbench._lock:
        workbench._tickets.clear()
    assert post(c, url, revision=1, content=draft).status_code == 200
    p = prepare(c, url, revision=2)
    row = p["evidence"]["rows"]["result:0"]
    assert row["structure"]["position"] == "337" and row["ambiguity"] and not row["hit"]
    assert row["metric"] == "FDR_BH" and row["value"] == "0.3424"
    assert "abstract_excerpt" not in str(p)
    assert "99" not in str(row["literature"]["references"])
    assert "structure:0" in p["sources"] and "figure:0" in p["sources"]
    g = prepare(c, url, "figure:0", 2)
    assert not g["evidence"]["rows"]
    lit = prepare(c, url, "literature:0", 2, abstracts=True)
    assert "Test Asn-361" in str(lit) and "1IVO" not in str(lit)
    provider["reply"] = json.dumps({"literature:0": "摘要提到该位点，仍需核对实验条件。"})
    r = generate(c, url, lit).json()
    assert "PMID 47" in r["suggestions"][0]["sources"]
    assert "private-image" not in str(provider["calls"])
    pin["structure"]["selected"]["position"] = "361"
    post(c, url, revision=2, content=draft)
    assert post(c, url + "/assist/preview", revision=3, target="structure:0").status_code == 409
    assert "structure:0" not in prepare(c, url, revision=3)["sources"]


def test_no_provider_and_stale_request(ready, monkeypatch):
    c, url, draft, _ = fixture(ready)
    post(c, url, revision=0, content=draft)
    assert prepare(c, url)["token"] is None
    assert post(c, url+"/assist/preview", revision=1, target="full", arbitrary="text").status_code == 422
    assert c.post(url + "/assist/preview", json={"target":"full","revision":1}).status_code == 403
    assert post(c, url+"/assist/preview",revision=1,target="structure:0").status_code == 422


def test_provider_errors_and_invented_sources(ready, provider):
    c, url, draft, _ = fixture(ready)
    post(c, url, revision=0, content=draft)
    provider["error"] = True
    r = generate(c, url, prepare(c, url))
    assert r.status_code == 502 and "test secret" not in r.text
    provider["error"] = False
    provider["reply"] = '{"summary":"Invented PMID 999.","discussion":"<script>alert(1)</script>","result:0":"This is significant."}'
    r = generate(c, url, prepare(c, url)).json()
    assert len(r["rejected"]) == 3 and not r["suggestions"]
    provider["reply"] = '{"summary":"wrong","unexpected":"text"}'
    assert generate(c, url, prepare(c, url, "summary")).status_code == 502
    assert c.get(url).json() == dict(content=draft, revision=1)


def test_recheck_ownership_revisions_and_stats(ready, provider, monkeypatch):
    c, url, draft, table = fixture(ready)
    post(c, url, revision=0, content=draft)
    p = prepare(c, url)
    other = TestClient(module.app)
    signup(other, "scope-" + uuid.uuid4().hex[:10])
    assert generate(other, url, p).status_code == 404
    assert generate(c, url.replace(ready[2],ready[5]()[0]), p).status_code == 409
    post(c, url, revision=1, content=draft)
    assert generate(c, url, p).status_code == 409
    p = prepare(c, url, revision=2)
    monkeypatch.setenv("OPENAI_MODEL", "changed-after-preview")
    assert generate(c, url, p).status_code == 409
    p = prepare(c, url, revision=2)
    table.write_text(table.read_text().replace("0.52", "0.51"))
    assert generate(c, url, p).status_code == 409 and not provider["calls"]
    draft["pins"][0]["row"]["value"]="0.01"
    post(c, url, revision=2, content=draft)
    assert post(c, url + "/assist/preview", revision=3, target="full").status_code == 409



def test_evidence_identifiers_and_negation():
    row = {"hit": False, "site": "N361", "accession": "P00533"}
    data = dict(run={"branch": "G2"}, rows={"result:0": row}, language="zh",
                targets={"result:0": ["result:0"]})
    for msg in ("包含 N361 的位点组未达到显著性阈值。", "P00533 位点组未见显著差异。"):
        ok, _ = ai._validate(json.dumps({"result:0": msg}), data)
        assert ok["result:0"] == msg
    for msg in ("N3610 不显著", "P00534 未达到阈值", "P00533 变化显著", "P 值为 0.04"):
        ok, rejected = ai._validate(json.dumps({"result:0": msg}), data)
        assert not ok and rejected
    data["language"] = "en"
    assert ai._validate('{"result:0":"This contrast is not statistically significant."}', data)[0]


def test_hidden_overview_and_invalid_pins(ready):
    client, url, draft, _ = fixture(ready)
    draft["sections"] = ["Selections"]
    assert client.post(url, headers=HEADERS, json={"revision": 0, "content": draft}).is_success
    res = client.post(url + "/assist/preview", headers=HEADERS,
                      json={"revision": 1, "target": "full"})
    assert "counts" not in res.json()["evidence"]["run"]
    draft["pins"] = 1
    assert client.post(url, headers=HEADERS, json={"revision": 1, "content": draft}).status_code == 422
