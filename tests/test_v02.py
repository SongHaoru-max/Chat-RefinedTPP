import io
import json
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import assistant
from test_platform import HEADERS, signup, create, module


def test_preview_and_table_scoping():
    with TestClient(module.app, base_url='http://localhost') as client:
        signup(client, 'v02-preview')
        tid = create(client, 'P2')
        assert client.post(f'/api/tasks/{tid}/example',headers=HEADERS).status_code == 200
        preview = client.get(f'/api/tasks/{tid}/files/protein/preview').json()
        assert len(preview['rows']) == 10 and len(preview['columns']) > 6
        assert client.get('/api/resources/api-setup').status_code == 200
        response = client.post(f'/api/tasks/{tid}/chat/stream',json={'text':'What is the CV?'},headers=HEADERS)
        assert '"type": "done"' in response.text
        rid = 'v02-table-fixture'
        folder = module.run_path(rid)
        (folder/'inputs'/'tables').mkdir(parents=True,exist_ok=True)
        (folder/'inputs'/'tables'/'test.csv').write_text('protein,delta\nA,0.2\nB,0.3\n')
        uid = client.get('/api/me').json()['id']
        module.write('INSERT INTO runs(id,task_id,user_id,status,created) VALUES(?,?,?,?,?)',(rid,tid,uid,'succeeded',module.now()))
        result = client.get(f'/api/runs/{rid}/table',params={'path':'inputs/tables/test.csv','q':'B'}).json()
        assert result['total'] == 1 and result['rows'] == [['B','0.3']]
        assert client.get(f'/api/runs/{rid}/table',params={'path':'../../platform.sqlite3'}).status_code == 404
        stranger = TestClient(module.app,base_url='http://localhost')
        signup(stranger,'v02-other')
        assert stranger.get(f'/api/tasks/{tid}/files/protein/preview').status_code == 404
        assert stranger.get(f'/api/runs/{rid}/table',params={'path':'inputs/tables/test.csv'}).status_code == 404


def test_streaming_tool_protocol(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    monkeypatch.setenv('OPENAI_MODEL','test-model')
    outputs = [
        {'output':[{'type':'function_call','name':'get_analysis_context','arguments':'{}','call_id':'ctx'}]},
        {'output':[{'type':'function_call','name':'propose_configuration','arguments':json.dumps({'patch_json':'{"cv_threshold":0.5}'}),'call_id':'proposal'}]},
        {'output':[{'type':'message','content':[{'type':'output_text','text':'Review this proposal.'}]}]}
    ]
    def provider(req,timeout):
        body = json.loads(req.data)
        assert body['stream'] is True and body['store'] is False
        output = outputs.pop(0)
        events = []
        if not outputs:
            events.append({'type':'response.output_text.delta','delta':'Review this proposal.'})
        events.append({'type':'response.completed','response':output})
        return io.BytesIO(''.join('data: '+json.dumps(e)+'\n\n' for e in events).encode())
    actions,events = [],[]
    def act(name,args):
        actions.append((name,args))
        return {'status':'proposed_for_review'}
    with patch.object(assistant.urllib.request,'urlopen',provider):
        answer,trace = assistant.respond([], 'Suggest CV 0.5',{'branch':'P2'},act,events.append)
    assert answer == 'Review this proposal.'
    assert trace == ['get_analysis_context','get_analysis_context','propose_configuration']
    assert actions[0][0] == 'propose_configuration'
    assert any(e['type']=='delta' for e in events)


def test_model_proposals_do_not_mutate_saved_config(monkeypatch):
    monkeypatch.setattr(module.assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_MODEL','test-only')
    def model(history,text,context,actions,emit):
        assert 'peptide_samples' not in context['config']
        actions('propose_configuration',{'patch_json':'{"cv_threshold":0.55}'})
        actions('request_analysis_run',{})
        return 'Review the proposed CV before running.', ['propose_configuration','request_analysis_run']
    monkeypatch.setattr(module.assistant,'respond',model)
    with TestClient(module.app,base_url='http://localhost') as client:
        signup(client,'v02-proposal')
        tid=create(client,'P2')
        client.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        old=client.get(f'/api/tasks/{tid}').json()['config']
        response=client.post(f'/api/tasks/{tid}/chat',json={'text':'Suggest CV 0.55 and prepare a run'},headers=HEADERS)
        assert response.status_code == 200, response.text
        task=client.get(f'/api/tasks/{tid}').json()
        assert task['config'] == old
        assert not task['runs']
        assert any(m['role']=='proposal' for m in task['messages'])
        assert any(m['role']=='run_review' for m in task['messages'])
