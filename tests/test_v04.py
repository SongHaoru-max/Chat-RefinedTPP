"""v0.4 behavioral acceptance: design, reviewed snapshots, graph isolation and evidence."""
import hashlib
import json
from pathlib import Path
import time
from fastapi.testclient import TestClient
from backend import agent, assistant
from test_platform import module, HEADERS, signup, create


def test_intake_recommends_and_preserves_design_across_turns(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as c:
        signup(c,'v04-intake')
        c.post('/api/intake',json={'text':'完整蛋白组，3个生物学重复'},headers=HEADERS)
        c.post('/api/intake',json={'text':'sample1是Treatment 1，sample2是Vehicle'},headers=HEADERS)
        d=c.get('/api/intake/design').json()
        assert d['assessment']['recommendation']=='P2'
        assert d['design']['biological_replicates']==3
        assert d['assessment']['suggested_protein_mapping']=={'1':'Treatment 1','2':'Vehicle'}
        assert d['trace'][:4]==['Understand request','Check experimental design','Read scoped evidence','Compose grounded reply']
        assert c.get('/api/tasks').json()==[]
        t=c.post('/api/tasks',json={'branch':'P2','initial_intent':'继续完整蛋白组实验'},headers=HEADERS).json()
        assert t['agent']['design']['biological_replicates']==3
        other=TestClient(module.app);signup(other,'v04-intake-other')
        assert other.get('/api/intake/design').json()['design']['notes']==''
        assert other.get('/api/tasks/'+t['id']+'/design').status_code==404


def test_design_conflicts_block_review_but_explicit_correction_resolves(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as c:
        signup(c,'v04-conflicts');tid=create(c,'P2')
        c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        r=c.post(f'/api/tasks/{tid}/chat',json={'text':'完整蛋白组，2个生物学重复，运行分析'},headers=HEADERS)
        assert r.status_code==200
        assert 'cannot start' in r.json()['content']
        assert c.post(f'/api/tasks/{tid}/review',headers=HEADERS).status_code==422
        c.put(f'/api/tasks/{tid}/design',json={'analyte':'protein','biological_replicates':3},headers=HEADERS)
        assert c.post(f'/api/tasks/{tid}/review',headers=HEADERS).status_code==200
        assert not c.get('/api/tasks/'+tid).json()['runs']


def test_review_requires_current_owned_snapshot_expiry_and_one_use(monkeypatch):
    # Keep queue idle: this acceptance test targets authorization and snapshots, not computation.
    monkeypatch.setattr(module,'worker',lambda:module.STOP.wait(20))
    with TestClient(module.app) as c:
        signup(c,'v04-review');tid=create(c,'P2')
        c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        assert c.post(f'/api/tasks/{tid}/runs',headers=HEADERS).status_code==422
        review=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()
        cfg=c.get('/api/tasks/'+tid).json()['config'];cfg['cv_threshold']=.6
        c.put(f'/api/tasks/{tid}/config',json=cfg,headers=HEADERS)
        assert c.post(f'/api/tasks/{tid}/runs',json={'review_token':review['token']},headers=HEADERS).status_code==409
        review=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()
        # A different account cannot use a valid ticket.
        other=TestClient(module.app);signup(other,'v04-review-other')
        assert other.post(f'/api/tasks/{tid}/runs',json={'review_token':review['token']},headers=HEADERS).status_code==404
        tokenhash=hashlib.sha256(review['token'].encode()).hexdigest()
        module.write('UPDATE run_reviews SET created=? WHERE token=?',(time.time()-601,tokenhash))
        assert c.post(f'/api/tasks/{tid}/runs',json={'review_token':review['token']},headers=HEADERS).status_code==409
        review=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()
        rid=c.post(f'/api/tasks/{tid}/runs',json={'review_token':review['token']},headers=HEADERS).json()['id']
        frozen=json.loads((module.run_path(rid)/'manifest.json').read_text())
        assert frozen['review_fingerprint'] and frozen['preflight']['ok']
        module.write("UPDATE runs SET status='cancelled' WHERE id=?",(rid,))
        assert c.post(f'/api/tasks/{tid}/runs',json={'review_token':review['token']},headers=HEADERS).status_code==409


def test_review_detects_replaced_file_even_with_same_filename(monkeypatch):
    with TestClient(module.app) as c:
        signup(c,'v04-review-file');tid=create(c,'P2')
        c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        token=c.post(f'/api/tasks/{tid}/review',headers=HEADERS).json()['token']
        file=Path(module.task_files(module.own_task(tid,module.query('SELECT * FROM users WHERE email=?',('v04-review-file@example.org',),one=True)))['protein'])
        file.write_bytes(file.read_bytes()+b'\n')
        assert c.post(f'/api/tasks/{tid}/runs',json={'review_token':token},headers=HEADERS).status_code==409


def test_model_turn_receives_collected_design_without_changing_parameters(monkeypatch):
    seen=[]
    monkeypatch.setattr(assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_MODEL','mock-provider')
    def respond(history,text,context,actions=None,emit=None):
        seen.append(context)
        assert actions('get_experiment_design',{})['biological_replicates']==3
        return 'Design inspected; no run started.',[]
    monkeypatch.setattr(assistant,'respond',respond)
    with TestClient(module.app) as c:
        signup(c,'v04-graph-model');tid=create(c,'P2')
        before=c.get('/api/tasks/'+tid).json()['config']
        r=c.post(f'/api/tasks/{tid}/chat',json={'text':'完整蛋白组，3个生物学重复'},headers=HEADERS)
        assert r.status_code==200,r.text
        saved=c.get('/api/tasks/'+tid).json()
        assert saved['config']==before and saved['runs']==[]
        assert saved['agent']['design']['biological_replicates']==3
        assert seen[0]['design_assessment']['recommendation']=='P2'
        assert 'Understand request' in saved['agent']['trace']


def test_factual_report_top_hits_exclude_nonhits_and_sources_are_hashed(tmp_path):
    from backend.reporting_v04 import extend_report
    output=tmp_path/'inputs/Branch06_G2_output';(output/'tables').mkdir(parents=True);(output/'metadata').mkdir()
    (output/'metadata/run_parameters.json').write_text('{}')
    (output/'tables/site_groups_significance.csv').write_text('SiteGroupID,Mean_DeltaRm,Significant\nnonhit,100,False\nhitlow,0.2,True\nhithigh,0.3,True\n')
    (tmp_path/'report.html').write_text('<html></html>')
    manifest={'run_id':'selected-run','branch':'G2','config':{},'input_sha256':{}}
    summary={'pipeline_metadata':'inputs/Branch06_G2_output/metadata/run_parameters.json','statistical_route':'within_site_paired_t','counts':{}}
    evidence=extend_report(tmp_path,manifest,summary,'Recorded method')
    c=evidence['comparisons'][0]
    assert c['tested']==3 and c['hits']==2
    assert [x['SiteGroupID'] for x in c['top_hits']]==['hithigh','hitlow']
    assert all(hashlib.sha256((tmp_path/x['path']).read_bytes()).hexdigest()==x['sha256'] for x in evidence['sources'])
    assert 'selected-run' in (tmp_path/'report.md').read_text()


def test_rules_can_prepare_review_without_execution_and_persist_after_restart(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as c:
        signup(c,'v04-rules');tid=create(c,'G2');c.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        r=c.post(f'/api/tasks/{tid}/chat',json={'text':'G2，3个生物学重复，开始分析'},headers=HEADERS)
        assert r.status_code==200,r.text
        task=c.get('/api/tasks/'+tid).json()
        assert any(m['role']=='run_review' for m in task['messages'])
        assert task['runs']==[]
    with TestClient(module.app) as c:
        c.post('/api/auth/signin',json={'email':'v04-rules@example.org','password':'test-password-123'},headers=HEADERS)
        assert c.get('/api/tasks/'+tid).json()['agent']['design']['analyte']=='glycosite'


def test_responses_completed_tool_turn_is_replayed_whole(monkeypatch):
    import io
    monkeypatch.setenv('REFINEDTPP_MODEL_PROTOCOL','responses')
    monkeypatch.setenv('OPENAI_BASE_URL','https://example.org/v1')
    monkeypatch.setenv('OPENAI_API_KEY','fake')
    monkeypatch.setenv('OPENAI_MODEL','fake')
    replies=[{'output':[{'type':'reasoning','id':'r1','encrypted_content':'opaque'},{'type':'function_call','name':'get_analysis_context','arguments':'{}','call_id':'c1'}]},
             {'output':[{'type':'message','id':'m1','role':'assistant','content':[{'type':'output_text','text':'First'}]}]},
             {'output':[{'type':'message','role':'assistant','content':[{'type':'output_text','text':'Second'}]}]}]
    sent=[]
    def request(req,timeout):
        sent.append(json.loads(req.data));return io.BytesIO(json.dumps(replies.pop(0)).encode())
    monkeypatch.setattr(assistant.urllib.request,'urlopen',request)
    context={'saved_config':{'apply_bh':False}}
    assert assistant.respond([],'Inspect',context)[0]=='First'
    history=json.loads(json.dumps(context['_provider_turn']))
    assert assistant.respond([history],'Next',{})[0]=='Second'
    assert any(x.get('encrypted_content')=='opaque' for x in sent[-1]['input'])
    assert any(x.get('type')=='function_call_output' and x['call_id']=='c1' for x in sent[-1]['input'])
    assert not any(x.get('type')=='function_call' for x in sent[0]['input'])


def test_native_output_dir_does_not_require_input_neighbor_or_change_cwd(tmp_path,monkeypatch):
    # Exercise the public API with terminal input forbidden and an independent output directory.
    import os
    import builtins
    from pipelines.api import run
    from backend.contracts import ROOT
    cwd=os.getcwd();cfg=json.loads((ROOT/'examples/configs.json').read_text())['P2']
    monkeypatch.setattr(builtins,'input',lambda *_:(_ for _ in ()).throw(AssertionError('Native API prompted for input')))
    target=tmp_path/'independent-output'
    events=[]
    result=run(cfg,{'protein':ROOT/'examples/p2_protein.csv'},target,events.append,branch='P2')
    assert os.getcwd()==cwd
    assert Path(result.output_dir)==target
    assert (target/result.metadata).is_file()
    assert any(x['type']=='pipeline_completed' for x in events)


def test_pretask_file_inspection_is_owned_bounded_and_discards_bytes():
    from backend.contracts import ROOT
    with TestClient(module.app) as c:
        signup(c,'v04-header')
        with (ROOT/'examples/g2_peptide.csv').open('rb') as f:
            r=c.post('/api/intake/inspect',files={'file':('evidence.csv',f,'text/csv')},headers=HEADERS)
        assert r.status_code==200,r.text
        assert r.json()['kind']=='peptide' and r.json()['candidate_branches']==['G2']
        assert c.get('/api/tasks').json()==[]
        assert not list((module.DATA/'intake').glob('*.upload'))
        assert 'Header observation' in c.get('/api/intake/design').json()['design']['notes']
