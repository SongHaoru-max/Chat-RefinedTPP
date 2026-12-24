from test_platform import launch
import io
import json
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import assistant
from test_platform import module,HEADERS,signup,create,wait


def test_thinking_full_turn_replay_across_tool_and_next_user(monkeypatch):
    monkeypatch.setenv('OPENAI_BASE_URL','https://api.deepseek.com')
    monkeypatch.setenv('OPENAI_MODEL','deepseek-flash')
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    monkeypatch.setenv('REFINEDTPP_THINKING','enabled')
    monkeypatch.setenv('REFINEDTPP_REASONING_EFFORT','high')
    bodies=[]
    frames=[
        [{'choices':[{'delta':{'reasoning_content':'R1a'}}]},
         {'choices':[{'delta':{'reasoning_content':'R1b','tool_calls':[{'index':0,'id':'t1','function':{'name':'get_analysis_context','arguments':'{}'}}]},'finish_reason':'tool_calls'}]}],
        [{'choices':[{'delta':{'reasoning_content':'R2'}}]}, {'choices':[{'delta':{'content':'First answer'},'finish_reason':'stop'}]}],
        [{'choices':[{'delta':{'reasoning_content':'R3','content':'Next answer'},'finish_reason':'stop'}]}],
    ]
    def provider(req,timeout):
        bodies.append(json.loads(req.data))
        return io.BytesIO((''.join('data: '+json.dumps(e)+'\n\n' for e in frames.pop(0))+'data: [DONE]\n\n').encode())
    context={'saved_config':{'cv_threshold':.4}};events=[]
    with patch.object(assistant.urllib.request,'urlopen',provider):
        first,_=assistant.respond([],'Inspect',context,emit=events.append)
        # Serialize and restore exactly as a persisted completed turn.
        restored=json.loads(json.dumps(context['_provider_turn']))
        second,_=assistant.respond([{'_chat_messages':restored}],'Continue',{'saved_config':{'cv_threshold':.6}},emit=events.append)
    assert (first,second)==('First answer','Next answer')
    assert all(b['thinking']=={'type':'enabled'} and b['reasoning_effort']=='high' and 'tool_choice' not in b for b in bodies)
    assert bodies[1]['messages'][-2]['reasoning_content']=='R1aR1b'
    old_assistant=[m for m in bodies[2]['messages'] if m['role']=='assistant']
    assert [m['reasoning_content'] for m in old_assistant]==['R1aR1b','R2']
    assert any(e['type']=='thinking' for e in events)
    assert all('reasoning_content' not in e for e in events)  # UI receives status, not provider reasoning


def test_intake_is_owned_persistent_and_does_not_create_task(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as client:
        signup(client,'v032-intake')
        before=client.get('/api/tasks').json()
        r=client.post('/api/intake',json={'text':'sample1 treatment1, sample2 treatment2, sample3 Vehicle'},headers=HEADERS)
        assert r.status_code==200 and len(r.json())==2
        assert client.get('/api/tasks').json()==before
        assert client.get('/api/intake').json()==r.json()
        other=TestClient(module.app);signup(other,'v032-intake-other')
        assert other.get('/api/intake').json()==[]
        tid=client.post('/api/tasks',json={'name':'Confirmed P2','branch':'P2','initial_intent':r.json()[0]['content']},headers=HEADERS).json()['id']
        assert client.get('/api/tasks/'+tid).json()['messages'][0]['content']==r.json()[0]['content']


def test_provider_turns_saved_and_loaded_without_reasoning_in_ui(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_BASE_URL','https://api.deepseek.com')
    monkeypatch.setenv('OPENAI_MODEL','deepseek-flash')
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    seen=[]
    def provider(req,timeout):
        seen.append(json.loads(req.data))
        return io.BytesIO(json.dumps({'choices':[{'message':{'role':'assistant','content':'Saved answer','reasoning_content':'provider-only-data'},'finish_reason':'stop'}]}).encode())
    with TestClient(module.app) as client,patch.object(assistant.urllib.request,'urlopen',provider):
        signup(client,'v032-history');tid=create(client,'P2')
        for text in ['Check','Continue']:
            assert client.post(f'/api/tasks/{tid}/chat',json={'text':text,'thinking':'enabled'},headers=HEADERS).status_code==200
        assert len(module.query('SELECT * FROM provider_turns WHERE task_id=?',(tid,)))==2
        assert 'provider-only-data' not in client.get('/api/tasks/'+tid).text
        assert any(m.get('reasoning_content')=='provider-only-data' for m in seen[1]['messages'])
        # Changing mode starts a compatible history rather than replaying the old tool chain.
        client.post(f'/api/tasks/{tid}/chat',json={'text':'Standard','thinking':'disabled'},headers=HEADERS)
        assert not any(m.get('reasoning_content')=='provider-only-data' for m in seen[-1]['messages'])


def test_analysis_auto_render_and_frozen_sources(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as client:
        signup(client,'v032-auto-render');tid=create(client,'P2')
        client.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        rid=launch(client,tid).json()['id']
        result=wait(client,rid);assert result['status']=='succeeded'
        source=module.run_path(rid)/'inputs/Branch02_P2_output'
        frozen={str(p):module.file_hash(p) for p in source.rglob('*') if p.is_file()}
        end=time.time()+120
        while time.time()<end:
            result=client.get('/api/runs/'+rid).json()
            if result['figures_status'] not in ('queued','running'):break
            time.sleep(.25)
        assert result['figures_status']=='succeeded' and result['report_status']=='succeeded' and not any(j and j['status'] in ('queued','running') for j in result.get('report_jobs',{}).values()),result['figures_error']
        assert result['figure_manifest']['figures']
        assert not any('correlation' in f['name'] for f in result['figure_manifest']['figures'])
        assert frozen=={str(p):module.file_hash(p) for p in source.rglob('*') if p.is_file()}
        assert result['summary']['normality_evidence']
        assert client.get(f'/api/runs/{rid}/download').status_code==200


def test_legacy_database_upgrade_preserves_saved_records(tmp_path,monkeypatch):
    import sqlite3
    database=tmp_path/'platform.sqlite3'
    # Exact pre-v032 schemas, including an old stored conversation.
    with sqlite3.connect(database) as db:
        db.executescript('''CREATE TABLE users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL);
        CREATE TABLE tasks(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,name TEXT NOT NULL,branch TEXT NOT NULL,config TEXT NOT NULL,files TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL,deleted INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL,role TEXT NOT NULL,content TEXT NOT NULL,created REAL NOT NULL);
        INSERT INTO users VALUES('old-user','old@example.org','old-password-hash');
        INSERT INTO tasks VALUES('old-task','old-user','Old task','P2','{}','{}',1,0);
        INSERT INTO messages VALUES(17,'old-task','assistant','Previous saved reply',1);''')
    monkeypatch.setattr(module,'DB',database)
    module.initialize()
    assert module.query('SELECT * FROM messages')[0]['id']==17
    assert module.query('SELECT * FROM users')[0]['password']=='old-password-hash'
    assert module.query('SELECT * FROM tasks')[0]['name']=='Old task'
    assert {'figure_jobs','provider_turns','intake_messages','intake_turns'} <= {x['name'] for x in module.query("SELECT name FROM sqlite_master WHERE type='table'")}


def test_reference_check_detects_wrong_fasta(tmp_path):
    from backend.preflight import design_report
    from backend.contracts import ROOT,AnalysisConfig
    fasta=tmp_path/'wrong.fasta';fasta.write_text('>UNRELATED\nMAAANASTVKGGGG\n')
    cfg=AnalysisConfig(**json.loads((ROOT/'examples/configs.json').read_text())['G2'])
    report=design_report('G2',cfg,{'protein':str(ROOT/'examples/g2_protein.csv'),'peptide':str(ROOT/'examples/g2_peptide.csv'),'fasta':str(fasta)})
    assert not report['ok']
    assert report['reference_accession_check']['present_in_fasta']==0
    assert any('No peptide accessions match' in e for e in report['errors'])


def test_top25_filters_hits_before_ranking_and_does_not_fill():
    import pandas as pd
    from backend.figures import top_site_hits
    frame=pd.DataFrame({'name':['not_a_hit']+[f'hit{i}' for i in range(30)],'mean':[999]+list(range(30)),'hit':[False]+[True]*30})
    result=top_site_hits(frame,frame.hit,'mean')
    assert len(result)==25 and result.name.tolist()==[f'hit{i}' for i in range(29,4,-1)]
    assert top_site_hits(frame,frame.name.isin(['hit0','hit2']),'mean').name.tolist()==['hit2','hit0']
    assert top_site_hits(frame,frame['mean']>1000,'mean').empty
