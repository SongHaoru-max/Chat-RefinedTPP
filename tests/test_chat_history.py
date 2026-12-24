"""Message identity must survive multiple turns and task reloads."""
from fastapi.testclient import TestClient
from test_platform import HEADERS, signup, create, module


def test_history_ids_remain_unique_and_stable(monkeypatch):
    monkeypatch.setattr(module.assistant,'available',lambda:False)
    with TestClient(module.app) as client:
        signup(client,'history-regression')
        tid=create(client,'P2')
        before=[]
        for text in ('What is the CV threshold?','Explain this branch','What errors are recorded?'):
            response=client.post(f'/api/tasks/{tid}/chat/stream',json={'text':text},headers=HEADERS)
            assert '"type": "done"' in response.text
            messages=client.get(f'/api/tasks/{tid}').json()['messages']
            ids=[m.get('id') for m in messages]
            assert all(i is not None for i in ids), 'Persistent message IDs are missing from API'
            assert len(ids)==len(set(ids)), 'History IDs collide'
            assert messages[:len(before)]==before, 'Previous messages changed after a new turn'
            before=messages
        reloaded=client.get(f'/api/tasks/{tid}').json()['messages']
        assert reloaded==before
        assert len(reloaded)==7  # initial guidance + three user/assistant pairs
        assert [m['content'] for m in reloaded if m['role']=='user']==['What is the CV threshold?','Explain this branch','What errors are recorded?']
