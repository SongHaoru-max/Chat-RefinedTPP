import re
from fastapi.testclient import TestClient
from test_platform import module,HEADERS,signup


def test_intake_local_rules_routes_before_requesting_files(monkeypatch):
    monkeypatch.setattr(module.assistant,'available',lambda:False)
    with TestClient(module.app) as client:
        signup(client,'ui-local')
        response=client.post('/api/intake',json={'text':'Bulk proteome, 3 bio replicates'},headers=HEADERS)
        assert response.status_code==200
        answer=response.json()[-1]['content']
        assert 'P2' in answer and not re.search(r'[\u4e00-\u9fff]',answer)
        design=client.get('/api/intake/design').json()
        assert design['assessment']['recommendation']=='P2'
        assert design['design']['biological_replicates']==3
        assert not any('Upload the' in q for q in design['assessment']['questions'])
        assert client.get('/api/tasks').json()==[]
        created=client.post('/api/tasks',json={'branch':'P2','initial_intent':'Bulk proteome, 3 bio replicates'},headers=HEADERS)
        assert created.status_code==200
        assert created.json()['agent']['design']['notes']=='Bulk proteome, 3 bio replicates'


def test_intake_explicit_language_changes_with_latest_input(monkeypatch):
    seen=[]
    monkeypatch.setattr(module.assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_MODEL','ui-mock')
    def respond(history,text,context,*args,**kwargs):
        seen.append(context)
        return 'P2. Choose the branch below.',[]
    monkeypatch.setattr(module.assistant,'respond',respond)
    with TestClient(module.app) as client:
        signup(client,'ui-language')
        for text in ['Whole proteome, 3 biological replicates','请用中文解释']:
            assert client.post('/api/intake',json={'text':text},headers=HEADERS).status_code==200
        assert [c['response_language'] for c in seen]==['English','Chinese']
        assert all('Do not ask for uploads' in c['note'] for c in seen)
