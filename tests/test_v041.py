"""Report queue/process acceptance with real subprocesses and a local mock provider."""
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest
from fastapi.testclient import TestClient
from backend import agent
from backend.evidence import table_facts
from test_platform import module,HEADERS,signup,create,launch


def until(check,seconds=20):
    deadline=time.time()+seconds
    while time.time()<deadline:
        value=check()
        if value:return value
        time.sleep(.05)
    raise AssertionError('Timed out waiting for report state')

@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setenv('REFINEDTPP_ENABLE_LLM','0')
    with TestClient(module.app) as c:
        signup(c,'queue-'+uuid.uuid4().hex[:8]);tid=create(c,'P2');uid=c.get('/api/me').json()['id']
        def add_run():
            rid=uuid.uuid4().hex;folder=module.run_path(rid);out=folder/'inputs/Branch02_P2_output';(out/'tables').mkdir(parents=True);(out/'metadata').mkdir()
            cfg={'protein_samples':{'1':'Vehicle','2':'Treatment'},'vehicle':'Vehicle','cv_threshold':.4,'apply_bh':False,'bin_size':50,'min_unique_peptides':1}
            (folder/'manifest.json').write_text(json.dumps({'run_id':rid,'branch':'P2','config':cfg,'input_sha256':{},'platform_version':'0.4.1','design':{'analyte':'protein','biological_replicates':3}}))
            (out/'metadata/run_metadata.json').write_text(json.dumps({'analysis_mode':'any_condition_non_normal_adjusted_rm_paired_t_two_tailed','counts':{'tested':60}}))
            table=out/'tables/11_pqe_significance_Treatment.csv'
            table.write_text('protein_quantitative_entity_id,mean_delta_rm,p_value,significant\n'+''.join(f'PQE{i:04d},{i/100},0.01,{i%10==0}\n' for i in range(60)))
            module.write("INSERT INTO runs(id,task_id,user_id,status,analysis_status,report_status,created) VALUES(?,?,?,'succeeded','succeeded','pending',?)",(rid,tid,uid,time.time()))
            return rid,folder,table
        rid,folder,table=add_run()
        yield c,tid,rid,folder,table,add_run

def state(c,rid,kind='facts'):
    return c.get(f'/api/runs/{rid}/reports').json()[kind]

def terminal(c,rid,kind='facts',seconds=20):
    return until(lambda:(j if (j:=state(c,rid,kind)) and j['status'] not in ('queued','running') else None),seconds)

@pytest.fixture
def provider(monkeypatch):
    calls=[];body={'answer':'该运行的结论仅依据事实报告，不能证明因果关系。[E1]'}
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            response=json.dumps({'output':[{'type':'message','content':[{'type':'output_text','text':body['answer']}]}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(response)
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    for k,v in {'REFINEDTPP_ENABLE_LLM':'1','OPENAI_MODEL':'local-mock','OPENAI_API_KEY':'test-only','OPENAI_BASE_URL':f'http://127.0.0.1:{server.server_port}/v1','REFINEDTPP_MODEL_PROTOCOL':'responses'}.items():monkeypatch.setenv(k,v)
    try:yield calls,body
    finally:server.shutdown();thread.join(timeout=3);server.server_close()


def test_queue_facts_is_background_readable_and_sources_are_owned(ready):
    c,tid,rid,folder,table,add_run=ready
    before=hashlib.sha256(table.read_bytes()).hexdigest();start=time.monotonic()
    result=c.post(f'/api/runs/{rid}/report',headers=HEADERS)
    assert result.status_code==200 and result.json()['status']=='queued'
    assert time.monotonic()-start<2
    job=terminal(c,rid);assert job['status']=='succeeded',job
    evidence=json.loads((folder/'report_evidence.json').read_text());assert evidence['comparisons'][0]['hits']==6
    page=c.get(f'/api/runs/{rid}/report/view');assert page.status_code==200 and 'Open source table' in page.text and f'/api/runs/{rid}/evidence?path=' in page.text
    path='inputs/Branch02_P2_output/tables/'+table.name
    assert c.get(f'/api/runs/{rid}/evidence',params={'path':path}).status_code==200
    assert c.get(f'/api/runs/{rid}/evidence',params={'path':'../../platform.sqlite3'}).status_code==404
    other=TestClient(module.app);signup(other,'queue-other-'+rid[:8]);assert other.get(f'/api/runs/{rid}/report/view').status_code==404
    assert hashlib.sha256(table.read_bytes()).hexdigest()==before


def test_whole_table_aggregation_does_not_infer_from_excerpt(ready):
    c,tid,rid,folder,table,_=ready
    facts=table_facts(folder,table.relative_to(folder).as_posix())
    assert facts['table_rows']==60 and facts['matching_rows']==60 and facts['final_hits_among_matches']==6
    assert len(facts['rows'])==20 and len(facts['top_final_hits_by_mean_delta'])==6
    assert facts['top_final_hits_by_mean_delta'][0]['protein_quantitative_entity_id']=='PQE0050'
    with pytest.raises(ValueError):table_facts(folder,'../../platform.sqlite3')


def test_duplicate_jobs_cancel_and_no_partial_report_publication(ready,monkeypatch):
    c,tid,rid,folder,table,add=ready
    (folder/'report.html').write_text('previous-good-report')
    def slow(folder,kind,jid):
        output=folder/'report_jobs'/jid/'output'
        return [sys.executable,'-c',f'from pathlib import Path;import time;p=Path({str(output)!r});p.mkdir();(p/"report.html").write_text("partial-bad-report");time.sleep(15)']
    monkeypatch.setattr(module.REPORTS,'command',slow)
    first=c.post(f'/api/runs/{rid}/report',headers=HEADERS).json()
    until(lambda:(folder/'report_jobs'/first['id']/'output/report.html').is_file())
    second=c.post(f'/api/runs/{rid}/report',headers=HEADERS).json();assert second['id']==first['id']
    rid2,folder2,_=add();queued=c.post(f'/api/runs/{rid2}/report',headers=HEADERS).json()
    assert state(c,rid2)['status']=='queued'
    assert c.post(f'/api/runs/{rid}/reports/{first["id"]}/cancel',headers=HEADERS).json()['status']=='cancelled'
    assert (folder/'report.html').read_text()=='previous-good-report'
    c.post(f'/api/runs/{rid2}/reports/{queued["id"]}/cancel',headers=HEADERS)
    until(lambda:first['id'] not in module.REPORTS.processes)
    assert not (folder/'report_jobs'/first['id']/'output').exists()


def test_report_timeout_preserves_scientific_success_and_previous_report(ready,monkeypatch):
    c,tid,rid,folder,table,_=ready
    monkeypatch.setenv('REFINEDTPP_FACT_REPORT_TIMEOUT','1')
    monkeypatch.setattr(module.REPORTS,'command',lambda *args:[sys.executable,'-c','import time;time.sleep(10)'])
    (folder/'report.html').write_text('previous')
    c.post(f'/api/runs/{rid}/report',headers=HEADERS)
    assert terminal(c,rid)['status']=='timed_out'
    assert c.get('/api/runs/'+rid).json()['analysis_status']=='succeeded'
    assert (folder/'report.html').read_text()=='previous'


def test_model_citations_failure_retry_and_shared_model_limit(ready,provider):
    c,tid,rid,folder,table,_=ready;calls,body=provider
    c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert terminal(c,rid)['status']=='succeeded'
    original=(folder/'report.html').read_bytes();body['answer']='Unknown source [E999]'
    # Reports wait for a shared model slot rather than adding extra model concurrency.
    module.assistant.MODEL_SLOTS.acquire();module.assistant.MODEL_SLOTS.acquire()
    try:
        r=c.post(f'/api/runs/{rid}/interpretation',headers=HEADERS);assert r.status_code==200
        time.sleep(.4);assert state(c,rid,'interpretation')['status']=='queued' and not calls
    finally:
        module.assistant.MODEL_SLOTS.release();module.assistant.MODEL_SLOTS.release()
    failed=terminal(c,rid,'interpretation');assert failed['status']=='failed' and 'citations' in failed['error']
    assert (folder/'report.html').read_bytes()==original
    body['answer']='解释依据此运行的事实，不能据此推断因果关系。[E1]'
    r=c.post(f'/api/runs/{rid}/interpretation',headers=HEADERS);assert r.json()['id']!=failed['id']
    completed=terminal(c,rid,'interpretation');assert completed['status']=='succeeded',completed
    assert json.loads((folder/'interpretation_metadata.json').read_text())['model']=='local-mock'
    assert 'model_interpretation.md' in [x['path'] for x in c.get('/api/runs/'+rid).json()['artifacts']]
    assert not any('report_jobs/' in x['path'] for x in c.get('/api/runs/'+rid).json()['artifacts'])


def test_restart_marks_inflight_report_interrupted_and_does_not_retry_model(ready):
    c,tid,rid,folder,table,_=ready
    jid=uuid.uuid4().hex;uid=c.get('/api/me').json()['id']
    module.REPORTS.write("INSERT INTO report_jobs(id,run_id,user_id,kind,status,created) VALUES(?,?,?,'interpretation','running',?)",(jid,rid,uid,time.time()))
    module.REPORTS.initialize()
    assert state(c,rid,'interpretation')['status']=='interrupted'
    time.sleep(.4);assert state(c,rid,'interpretation')['id']==jid


def test_corrections_negated_runs_and_structured_sample_assignments():
    design=agent.extract_facts('P1，2个生物学重复；sample1是Vehicle，sample2是Treatment')
    assert design['unsupported']
    fixed=agent.extract_facts('更正，实际是P2，3个生物学重复；sample1才是Treatment，sample2才是Vehicle',design)
    assert not fixed['unsupported'] and fixed['biological_replicates']==3
    assert fixed['protein_samples']=={'1':'Treatment','2':'Vehicle'}
    for text in ('不要运行，解释这个结果','Read selected run','What is the result of this run?'):
        assert agent.plan({'text':text})['intent']!='run_review'
    assert agent.plan({'text':'请开始分析'})['intent']=='run_review'


def test_auto_model_preference_is_frozen_in_review_and_runs_after_reports(monkeypatch,provider):
    calls,body=provider
    with TestClient(module.app) as c:
        signup(c,'auto-'+uuid.uuid4().hex[:8]);tid=create(c,'P2');c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        first=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()
        assert c.put(f'/api/tasks/{tid}/report-preferences',json={'auto_model':True},headers=HEADERS).status_code==200
        assert c.post(f'/api/tasks/{tid}/runs',json={'review_token':first['token']},headers=HEADERS).status_code==409
        launched=launch(c,tid);assert launched.status_code==200,launched.text;rid=launched.json()['id']
        job=until(lambda:(j if (j:=state(c,rid,'interpretation')) and j['status'] not in ('queued','running') else None),90)
        assert job['status']=='succeeded',job
        assert json.loads((module.run_path(rid)/'manifest.json').read_text())['auto_model_report']
        assert state(c,rid,'facts')['status']=='succeeded' and calls


def test_agent_design_and_parameter_proposals_require_confirmation(ready,monkeypatch):
    c,tid,rid,folder,table,_=ready
    monkeypatch.setattr(module.assistant,'available',lambda:True);monkeypatch.setenv('OPENAI_MODEL','mock')
    def model(history,text,context,actions,emit):
        actions('propose_experiment_design',{'patch_json':'{"analyte":"protein","biological_replicates":3}','reason':'User explicitly described three matched replicates.'})
        actions('propose_configuration',{'patch_json':'{"cv_threshold":0.55}','reason':'User requested this CV threshold.'})
        return 'Review both proposals before applying.',[]
    monkeypatch.setattr(module.assistant,'respond',model)
    before=c.get('/api/tasks/'+tid).json()
    result=c.post(f'/api/tasks/{tid}/chat',json={'text':'Please suggest design and CV'},headers=HEADERS);assert result.status_code==200,result.text
    task=c.get('/api/tasks/'+tid).json();assert task['config']==before['config']
    assert task['agent']['design']['biological_replicates'] is None
    card=json.loads(next(m['content'] for m in task['messages'] if m['role']=='design_proposal'))
    assert card['reason'] and card['source'].endswith('pending user confirmation')
    applied=c.put(f'/api/tasks/{tid}/design',json=card['design'],headers=HEADERS);assert applied.status_code==200
    assert applied.json()['design']['biological_replicates']==3
    assert c.get('/api/tasks/'+tid).json()['config']==before['config']


def test_agent_aggregates_only_selected_run_and_reports_actual_totals(ready,monkeypatch):
    c,tid,rid,folder,table,add=ready
    rid2,folder2,table2=add();table2.write_text('protein_quantitative_entity_id,mean_delta_rm,p_value,significant\nOTHER,0.3,0.01,True\n')
    monkeypatch.setattr(module.assistant,'available',lambda:True);monkeypatch.setenv('OPENAI_MODEL','mock')
    seen=[]
    def model(history,text,context,actions,emit):
        facts=actions('summarize_result_table',{'path':table.relative_to(folder).as_posix(),'query':''});seen.append(facts)
        assert context['selected_run']['id']==rid and context['latest_run']['id']==rid2
        return f'Table contains {facts["table_rows"]} rows; {facts["final_hits_among_matches"]} final hits. Source: {facts["path"]}',[]
    monkeypatch.setattr(module.assistant,'respond',model)
    r=c.post(f'/api/tasks/{tid}/chat',json={'text':'Explain results in selected run','run_id':rid},headers=HEADERS)
    assert r.status_code==200,r.text
    assert '60 rows; 6 final hits' in r.json()['content'] and len(seen[0]['rows'])==20


def test_agent_report_tool_requires_request_and_uses_selected_run(ready,monkeypatch):
    c,tid,rid,folder,table,_=ready
    monkeypatch.setattr(module.assistant,'available',lambda:True);monkeypatch.setenv('OPENAI_MODEL','mock')
    replies=[]
    def model(history,text,context,actions,emit):
        r=actions('request_report_generation',{'kind':'facts'});replies.append(r)
        return r['status'],[]
    monkeypatch.setattr(module.assistant,'respond',model)
    assert c.post(f'/api/tasks/{tid}/chat',json={'text':'报告说明什么？','run_id':rid},headers=HEADERS).status_code==200
    assert replies[-1]['status']=='not_requested'
    assert state(c,rid) is None
    assert c.post(f'/api/tasks/{tid}/chat',json={'text':'请重新生成事实报告','run_id':rid},headers=HEADERS).status_code==200
    assert replies[-1]['run_id']==rid and replies[-1]['status']=='queued'
    assert terminal(c,rid)['status']=='succeeded'
