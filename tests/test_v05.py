"""v0.5 acceptance: identity, evidence scope, migration, history and recovery boundaries."""
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid
import pytest
from test_v041 import ready,provider,terminal
from test_platform import module,HEADERS,signup,create,launch
from backend.evidence import table_facts
from backend import migrations,memory
from backend.policy import validate_tool,policy_text
from backend.comparison import compare_results
from backend.reporting_v04 import extend_report


def test_g2_report_keeps_sites_ambiguity_and_reference_members(tmp_path):
    root=tmp_path;tables=root/'inputs/Branch06_G2_output/tables';tables.mkdir(parents=True)
    (root/'metadata.json').write_text('{}')
    (tables/'00_protein_quantitative_entity_member_map.csv').write_text('protein_quantitative_entity_id,uniprot_id\nPQE1,P11111\nPQE1,P22222\n')
    fields=['site_group_id','candidate_sites','candidate_accessions','mapping_status','canonical_pqe_id','delta_rm_mean','Significant','p_value']
    rows=[['SG1','P11111:N20;P22222:N25','P11111;P22222','ambiguous_candidate_sites','PQE1',.5,'True',.01],['SG2','P11111:N60','P11111','unique','PQE1',.9,'False',.001]]
    with (tables/'14_nglycosite_site_groups_significance_paired_t.csv').open('w',newline='') as f:w=csv.writer(f);w.writerow(fields);w.writerows(rows)
    evidence=extend_report(root,{'run_id':'g2-test','branch':'G2','config':{},'input_sha256':{}},{'pipeline_metadata':'metadata.json','statistical_route':'within_site_paired_t','counts':{}},'method')
    top=evidence['comparisons'][0]['top_hits'];assert len(top)==1 and top[0]['site_group_id']=='SG1'
    assert top[0]['candidate_sites']=='P11111:N20;P22222:N25' and top[0]['canonical_pqe_id']=='PQE1'
    assert top[0]['reference_pqe_member_accessions']=='P11111;P22222' and top[0]['mapping_status']=='ambiguous_candidate_sites'
    assert 'P11111:N20;P22222:N25' in (root/'report.html').read_text() and 'SG1' in (root/'report.md').read_text()
    facts=table_facts(root,'inputs/Branch06_G2_output/tables/14_nglycosite_site_groups_significance_paired_t.csv')
    assert facts['population']['aggregation_scope']=='whole_table' and facts['effect_column']=='delta_rm_mean'
    assert facts['final_hits_among_matches']==1 and facts['direction_counts_among_matches']['positive']==2
    subset=table_facts(root,facts['path'],'SG1');assert subset['matching_rows']==1 and subset['table_rows']==2
    assert subset['population']['aggregation_scope']=='literal_query_matches'


def test_report_versions_are_immutable_and_owned(ready):
    c,tid,rid,folder,table,_=ready
    c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert terminal(c,rid)['status']=='succeeded'
    first=c.get('/api/runs/'+rid).json()['report_versions'][0];frozen=folder/'report_versions'/first['id']/'report.html';digest=hashlib.sha256(frozen.read_bytes()).hexdigest()
    table.write_text(table.read_text().replace('True','False'))
    c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert terminal(c,rid)['status']=='succeeded'
    versions=c.get('/api/runs/'+rid).json()['report_versions'];assert len(versions)==2
    assert hashlib.sha256(frozen.read_bytes()).hexdigest()==digest
    page=c.get(f'/api/runs/{rid}/report/view',params={'version':first['id']});assert page.status_code==200 and '6</strong>' in page.text
    assert c.get(f'/api/runs/{rid}/report/view',params={'version':'../bad'}).status_code==404


def test_migration_backup_and_future_version_guard(tmp_path):
    path=tmp_path/'platform.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript('CREATE TABLE tasks(id TEXT PRIMARY KEY);CREATE TABLE runs(id TEXT PRIMARY KEY);CREATE TABLE provider_turns(id INTEGER);CREATE TABLE messages(id INTEGER);CREATE TABLE run_reviews(id INTEGER);INSERT INTO tasks VALUES("retained");')
    migrations.migrate(path)
    assert len(list((tmp_path/'backups').glob('*.sqlite3')))==1
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT id FROM tasks').fetchone()[0]=='retained'
        assert db.execute('PRAGMA user_version').fetchone()[0]==1
    migrations.migrate(path);assert len(list((tmp_path/'backups').glob('*.sqlite3')))==1
    with sqlite3.connect(path) as db:db.execute('PRAGMA user_version=999')
    with pytest.raises(RuntimeError,match='newer'):migrations.migrate(path)


def test_memory_retains_user_corrections_without_promoting_assistant_claims(ready):
    c,tid,rid,folder,table,_=ready;uid=c.get('/api/me').json()['id']
    module.write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'user','Correction: Sample 3 is Vehicle; unresolved: verify FASTA.',time.time()))
    module.write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'assistant','All 688 are positive.',time.time()))
    with module.connect() as db:
        summary=memory.update_memory(db,tid,uid,{'analyte':'glycosite'})
        assert memory.read_memory(db,tid,'another-user') is None
    assert 'Sample 3' in json.dumps(summary) and '688' not in json.dumps(summary)
    assert c.get('/api/tasks/'+tid).json()['memory']['design']['analyte']=='glycosite'


def test_tool_boundaries_and_lightweight_policy():
    validate_tool('summarize_result_table',{'path':'inputs/output/tables/a.csv','query':''})
    for name,args in [('shell',{}),('read_result_table',{'path':'../../a.csv','query':''}),('get_analysis_context',{'override':True})]:
        with pytest.raises(ValueError):validate_tool(name,args)
    text=policy_text();assert 'one-tailed test does not imply' in text and 'Entering QC and passing QC differ' in text


def test_run_comparison_uses_frozen_identity_and_hit_flags(ready):
    c,tid,rid,left,table,add=ready;rid2,right,table2=add()
    for folder in (left,right):
        m=json.loads((folder/'manifest.json').read_text());m.update(input_sha256={'protein':'same'},pipeline_sha256='fixed');(folder/'manifest.json').write_text(json.dumps(m))
    table2.write_text(table2.read_text().replace('PQE0000,0.0,0.01,True','PQE0000,0.0,0.01,False'))
    result=compare_results(left,right);assert result['compatible']
    assert result['comparisons'][0]['shared_hits']==5 and result['comparisons'][0]['left_only_hits']==1
    m=json.loads((right/'manifest.json').read_text());m['input_sha256']={'protein':'other'};(right/'manifest.json').write_text(json.dumps(m))
    assert not compare_results(left,right)['compatible']


def test_selected_run_history_does_not_leak_other_run_tools(ready,monkeypatch):
    c,tid,rid,folder,table,add=ready;rid2,_,_=add();seen=[]
    monkeypatch.setattr(module.assistant,'available',lambda:True);monkeypatch.setenv('OPENAI_MODEL','mock')
    key=module.assistant.provider_key(module.assistant.thinking_config()[0])
    module.write('INSERT INTO provider_turns(task_id,provider_key,messages,created,context_run_id) VALUES(?,?,?,?,?)',(tid,key,json.dumps({'_chat_messages':[{'role':'assistant','content':'OTHER-RUN-ONLY'}]}),time.time(),rid2))
    def reply(history,text,context,actions=None,emit=None):seen.append((history,context));return 'Read selected run only.',[]
    monkeypatch.setattr(module.assistant,'respond',reply)
    r=c.post('/api/tasks/'+tid+'/chat',headers=HEADERS,json={'text':'Explain selected run','run_id':rid});assert r.status_code==200,r.text
    assert 'OTHER-RUN-ONLY' not in json.dumps(seen[0][0]);assert seen[0][1]['selected_run']['id']==rid


def test_copy_run_settings_requires_explicit_endpoint_and_does_not_launch(ready):
    c,tid,rid,folder,table,_=ready
    before=len(c.get('/api/tasks/'+tid).json()['runs'])
    r=c.post('/api/runs/'+rid+'/copy-configuration',headers=HEADERS);assert r.status_code==200
    assert len(c.get('/api/tasks/'+tid).json()['runs'])==before
    assert c.get('/api/tasks/'+tid).json()['config']['cv_threshold']==.4


def test_repeated_review_submission_returns_same_active_run(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(module,'worker',lambda:module.STOP.wait(20))
    with TestClient(module.app) as c:
        signup(c,'idempotency-'+uuid.uuid4().hex[:8]);tid=create(c,'P2')
        c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        ticket=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()['token']
        first=c.post(f'/api/tasks/{tid}/runs',json={'review_token':ticket},headers=HEADERS)
        second=c.post(f'/api/tasks/{tid}/runs',json={'review_token':ticket},headers=HEADERS)
        assert first.status_code==second.status_code==200
        assert first.json()['id']==second.json()['id'] and second.json()['duplicate']
        assert len(c.get('/api/tasks/'+tid).json()['runs'])==1


@pytest.mark.skipif(__import__('sys').platform!='linux',reason='Linux lifecycle acceptance; Windows uses Job Objects and requires native validation.')
def test_worker_exits_when_parent_service_is_killed(tmp_path):
    import os,signal,subprocess,sys
    pidfile=tmp_path/'worker.pid'
    heartbeat=tmp_path/'heartbeat'
    child='''from backend.process_control import child_lifetime_guard
child_lifetime_guard()
import os,sys,time
from pathlib import Path
Path(sys.argv[1]).write_text(str(os.getpid()))
p=Path(sys.argv[1]+".heartbeat")
while True:
    p.write_text(str(time.monotonic()))
    time.sleep(.05)
'''
    parent='import os,subprocess,sys,time;subprocess.Popen([sys.executable,"-c",sys.argv[1],sys.argv[2]],env=dict(os.environ,REFINEDTPP_PARENT_PID=str(os.getpid())));time.sleep(60)'
    process=subprocess.Popen([sys.executable,'-c',parent,child,str(pidfile)],cwd=Path(__file__).resolve().parents[1]);pid=None
    heartbeat=Path(str(pidfile)+'.heartbeat')
    try:
        deadline=time.time()+10
        while not heartbeat.exists() and time.time()<deadline:time.sleep(.05)
        assert heartbeat.exists();pid=int(pidfile.read_text())
        before=heartbeat.read_text();time.sleep(.2);assert heartbeat.read_text()!=before
        process.kill();process.wait();time.sleep(.3)
        stopped=heartbeat.read_text();time.sleep(.3)
        assert heartbeat.read_text()==stopped,'Worker continued running after its parent service stopped'
    finally:
        if process.poll() is None:process.kill();process.wait()
        if pid:
            try:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass


def test_report_publication_restores_previous_files_if_registration_fails(tmp_path):
    from backend.report_versions import publish
    folder=tmp_path/'run';folder.mkdir();(folder/'report.html').write_text('previous-success')
    output=tmp_path/'output';output.mkdir();(output/'report.html').write_text('new-report');(output/'report.md').write_text('new-markdown')
    def fail(_):raise OSError('Simulated database publication failure')
    with pytest.raises(OSError):publish(folder,output,{'id':'new-version','run_id':'run','kind':'facts'},fail)
    assert (folder/'report.html').read_text()=='previous-success'
    assert not (folder/'report.md').exists() and not (folder/'report_versions/new-version').exists()
