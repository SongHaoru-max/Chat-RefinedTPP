from test_platform import launch
import io
import json
import urllib.error
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient
from backend import assistant
from backend.preflight import design_report
from backend.contracts import AnalysisConfig, ROOT
from test_platform import HEADERS, signup, create, module


def test_deepseek_streaming_tool_fragments_and_no_forced_choice(monkeypatch):
    monkeypatch.setenv('OPENAI_BASE_URL','https://api.deepseek.com')
    monkeypatch.setenv('OPENAI_MODEL','deepseek-flash')
    monkeypatch.setenv('OPENAI_API_KEY','test-secret')
    requests=[]
    frames=[
      [{'choices':[{'delta':{'tool_calls':[{'index':0,'id':'c1','function':{'name':'validate_current_inputs','arguments':'{'}}]}}]},
       {'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':'}'}}]},'finish_reason':'tool_calls'}]}],
      [{'choices':[{'delta':{'content':'CV is saved at 0.4.'}}]}, {'choices':[{'delta':{},'finish_reason':'stop'}]}]]
    def provider(req,timeout):
        body=json.loads(req.data);requests.append(body)
        assert req.full_url=='https://api.deepseek.com/chat/completions'
        assert 'tool_choice' not in body
        assert body['thinking']=={'type':'disabled'}
        return io.BytesIO((''.join('data: '+json.dumps(e)+'\n\n' for e in frames.pop(0))+'data: [DONE]\n\n').encode())
    actions=[];events=[]
    with patch.object(assistant.urllib.request,'urlopen',provider):
        reply,trace=assistant.respond([],'Check design',{'config':{'cv_threshold':.4}},lambda n,a:actions.append((n,a)) or {'ok':True},events.append)
    assert reply=='CV is saved at 0.4.'
    assert trace==['get_analysis_context','validate_current_inputs']
    assert actions==[('validate_current_inputs',{})]
    assert requests[0]['messages'][-1]=={'role':'user','content':'Check design'}
    assert json.loads(requests[0]['messages'][1]['content'].split(': ',1)[1])['config']['cv_threshold']==.4
    assert not any(m.get('tool_calls') for m in requests[0]['messages'])
    assert requests[1]['messages'][-1]['tool_call_id']=='c1'


def test_error_redaction():
    with patch.dict('os.environ',{'OPENAI_API_KEY':'private-key-value'}):
        err=urllib.error.HTTPError('https://api.deepseek.com',400,'bad',{},io.BytesIO(json.dumps({'error':{'message':'bad private-key-value Bearer another-secret sk-secret123'}}).encode()))
        message=assistant.provider_error(err)
    assert 'private-key-value' not in message and 'another-secret' not in message and 'sk-secret123' not in message
    assert '400' in message


def test_preflight_scans_rows_and_preserves_missingness(tmp_path):
    df=pd.read_csv(ROOT/'examples/p2_protein.csv')
    column=next(c for c in df if '126' in c)
    df[column]=df[column].astype(object)
    df.loc[0,column]='bad'
    df.loc[1,column]=None
    df.loc[2,column]=0
    path=tmp_path/'input.csv';df.to_csv(path,index=False)
    cfg=AnalysisConfig(**json.loads((ROOT/'examples/configs.json').read_text())['P2'])
    result=design_report('P2',cfg,{'protein':str(path)})
    assert result['ok'] and result['warnings']
    stats=result['files']['protein']['channels'][column]
    assert stats['non_numeric']==stats['missing']==stats['non_positive']==1
    assert result['files']['protein']['rows']==len(df)
    assert 'bad' in path.read_text()


def test_snapshot_comparison_and_context_scoping(monkeypatch):
    monkeypatch.setattr(assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_MODEL','test-model')
    captured=[]
    def respond(h,t,c,a,e): captured.append(c);return 'Saved and frozen configurations differ.',['get_analysis_context']
    monkeypatch.setattr(assistant,'respond',respond)
    with TestClient(module.app) as client:
        signup(client,'v03-owner');tid=create(client,'P2')
        client.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        uid=client.get('/api/me').json()['id']
        for rid,cv in [('v03-left',.4),('v03-right',.6)]:
            folder=module.run_path(rid);folder.mkdir(parents=True,exist_ok=True)
            (folder/'manifest.json').write_text(json.dumps({'config':{'cv_threshold':cv,'apply_bh':False},'input_sha256':{'protein':'same-hash'}}))
            module.write('INSERT INTO runs(id,task_id,user_id,status,created) VALUES(?,?,?,?,?)',(rid,tid,uid,'succeeded',module.now()))
        result=client.get(f'/api/tasks/{tid}/compare',params={'left':'v03-left','right':'v03-right'}).json()
        assert result['same_inputs']
        assert result['configuration_differences']==[{'field':'cv_threshold','left':.4,'right':.6}]
        response=client.post(f'/api/tasks/{tid}/chat',json={'text':'Compare settings'},headers=HEADERS)
        assert response.status_code==200
        assert captured[0]['config']['cv_threshold']==.4
        assert captured[0]['latest_run_config']['cv_threshold']==.6
        selected=client.post(f'/api/tasks/{tid}/chat',json={'text':'Read selected run','run_id':'v03-left'},headers=HEADERS)
        assert selected.status_code==200
        assert captured[-1]['selected_run_config']['cv_threshold']==.4
        assert captured[-1]['latest_run_config']['cv_threshold']==.6
        stranger = TestClient(module.app)
        signup(stranger,'v03-stranger')
        assert stranger.get(f'/api/tasks/{tid}/compare',params={'left':'v03-left','right':'v03-right'}).status_code==404


def test_model_connection_is_authenticated():
    with TestClient(module.app) as client:
        assert client.post('/api/model/test',headers=HEADERS).status_code==401


def test_two_task_queue_isolation(monkeypatch):
    from test_platform import wait
    monkeypatch.setattr(assistant,'available',lambda:False)
    with TestClient(module.app) as client:
        signup(client,'v03-queue');runs=[]
        for name,cv in [('first',.4),('second',.6)]:
            tid=create(client,'P2')
            task=client.post(f'/api/tasks/{tid}/example',headers=HEADERS).json()
            cfg=dict(task['config'],cv_threshold=cv)
            client.put(f'/api/tasks/{tid}/config',json=cfg,headers=HEADERS)
            r=launch(client,tid)
            assert r.status_code==200,r.text
            runs.append((r.json()['id'],cv))
        # The first pipeline takes long enough for the second to visibly queue.
        second=client.get('/api/runs/'+runs[1][0]).json()
        assert second['status']=='queued' and second['queue_position']==1
        assert len(module.PROCESSES)<=1
        for rid,cv in runs:
            outcome=wait(client,rid)
            assert outcome['status']=='succeeded',outcome['log'][-1500:]
            assert outcome['frozen_config']['cv_threshold']==cv
            m=json.loads((module.run_path(rid)/'manifest.json').read_text())
            assert all(str(module.run_path(rid)) in path for path in m['files'].values())
        assert module.run_path(runs[0][0])!=module.run_path(runs[1][0])
