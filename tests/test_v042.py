import hashlib
import json
from fastapi.testclient import TestClient
import pytest
from backend.report_markdown import render_markdown
from backend.input_contracts import file_requirements
from test_platform import module,HEADERS,signup
from test_v041 import ready,provider,terminal


def test_separate_experiment_discussions_and_owned_archive(monkeypatch):
    seen=[]
    monkeypatch.setattr(module.assistant,'available',lambda:True)
    monkeypatch.setenv('OPENAI_MODEL','mock')
    def respond(history,text,context,*args,**kwargs):
        seen.append((history,context))
        return 'Choose the suggested branch below.',[]
    monkeypatch.setattr(module.assistant,'respond',respond)
    with TestClient(module.app) as c:
        signup(c,'v042-sessions')
        def discuss(text):return c.post('/api/intake',json={'text':text},headers=HEADERS)
        assert discuss('Bulk proteome, 3 bio replicates').status_code==200
        p2=c.post('/api/tasks',json={'branch':'P2','initial_intent':'Bulk proteome, 3 bio replicates'},headers=HEADERS).json()
        assert c.get('/api/intake').json()==[]
        assert c.get('/api/intake/design').json()['design']['analyte']=='unknown'
        assert discuss('N-glycosite, 3 biological replicates').status_code==200
        assert seen[-1][0]==[]
        assert 'Bulk proteome' not in json.dumps(seen[-1][1])
        assert seen[-1][1]['file_requirements']['G2']['required_uploads']==['protein','peptide','fasta']
        g2=c.post('/api/tasks',json={'branch':'G2','initial_intent':'N-glycosite, 3 biological replicates'},headers=HEADERS).json()
        for task,expected,excluded in [(p2,'Bulk proteome','N-glycosite'),(g2,'N-glycosite','Bulk proteome')]:
            record=c.get('/api/tasks/'+task['id']).json()
            transcript=json.dumps(record['intake_history'])
            assert expected in transcript and excluded not in transcript
        other=TestClient(module.app);signup(other,'v042-sessions-other')
        assert other.get('/api/tasks/'+p2['id']).status_code==404


def test_reset_archives_all_draft_context_and_guards_active_reply(monkeypatch):
    monkeypatch.setattr(module.assistant,'available',lambda:False)
    with TestClient(module.app) as c:
        signup(c,'v042-reset');uid=c.get('/api/me').json()['id']
        c.post('/api/intake',json={'text':'P2, 3 biological replicates'},headers=HEADERS)
        module.write('INSERT INTO intake_turns(user_id,provider_key,messages,created) VALUES(?,?,?,?)',(uid,'mock','[]',1))
        module.CHAT_TASKS.add('intake:'+uid)
        try:
            assert c.post('/api/intake/reset',headers=HEADERS).status_code==409
            assert c.post('/api/tasks',json={'branch':'P2'},headers=HEADERS).status_code==409
            assert c.get('/api/tasks').json()==[]
        finally:module.CHAT_TASKS.discard('intake:'+uid)
        assert c.post('/api/intake/reset',headers=HEADERS).status_code==200
        assert c.get('/api/intake').json()==[]
        assert not module.query('SELECT * FROM intake_turns WHERE user_id=?',(uid,))
        assert c.get('/api/intake/design').json()['design']['notes']==''
        assert module.query('SELECT task_id FROM intake_archives WHERE user_id=?',(uid,))==[{'task_id':None}]


def test_english_report_default_explicit_chinese_and_safe_markdown(ready,provider):
    c,tid,rid,folder,table,add_run=ready;calls,body=provider
    body['answer']='# Findings\n\n**Measured**, not causal. [E1]\n\n| Metric | Value |\n| --- | --- |\n| Hit | 6 |\n\n- Inspect `QC`\n\n<script>alert(1)</script>'
    c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert terminal(c,rid)['status']=='succeeded'
    digest=hashlib.sha256(table.read_bytes()).hexdigest()
    queued=c.post(f'/api/runs/{rid}/interpretation',headers=HEADERS);assert queued.json()['language']=='en'
    assert terminal(c,rid,'interpretation')['status']=='succeeded'
    sent=json.dumps(calls[-1]);assert 'Write this report in English' in sent and '请用中文' not in sent
    page=(folder/'report.html').read_text(encoding='utf-8')
    assert '<h1>Findings</h1>' in page and '<strong>Measured</strong>' in page and '<th>Metric</th>' in page
    assert '<script>alert(1)</script>' not in page and '&lt;script&gt;' in page
    assert '<a href="#E1">[E1]</a>' in page
    queued=c.post(f'/api/runs/{rid}/interpretation',json={'language':'zh'},headers=HEADERS)
    assert queued.json()['language']=='zh'
    assert terminal(c,rid,'interpretation')['status']=='succeeded'
    assert 'Write this report in Chinese' in json.dumps(calls[-1])
    assert json.loads((folder/'interpretation_metadata.json').read_text(encoding='utf-8'))['language']=='zh'
    assert hashlib.sha256(table.read_bytes()).hexdigest()==digest


def test_wrong_report_language_retains_previous_report(ready,provider):
    c,tid,rid,folder,table,add_run=ready;calls,body=provider
    c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert terminal(c,rid)['status']=='succeeded'
    original=(folder/'report.html').read_bytes();body['answer']='这是一份错误语言的报告。'*15+' [E1]'
    c.post(f'/api/runs/{rid}/interpretation',headers=HEADERS)
    assert terminal(c,rid,'interpretation')['status']=='failed'
    assert (folder/'report.html').read_bytes()==original


def test_report_language_is_validated_and_reviewed(ready):
    c,tid,rid,folder,table,add_run=ready
    assert c.get('/api/tasks/'+tid).json()['report_preferences']=={'auto_model':False,'language':'en'}
    assert c.put(f'/api/tasks/{tid}/report-preferences',json={'auto_model':False,'language':'zh'},headers=HEADERS).status_code==200
    assert module.REPORTS.preferences(tid)['language']=='zh'
    manifest=folder/'manifest.json';frozen=json.loads(manifest.read_text(encoding='utf-8'));frozen['report_language']='zh';manifest.write_text(json.dumps(frozen),encoding='utf-8')
    queued=c.post(f'/api/runs/{rid}/report',headers=HEADERS);assert queued.json()['language']=='en'
    assert terminal(c,rid)['status']=='succeeded'
    assert c.post(f'/api/runs/{rid}/interpretation',json={'language':'fr'},headers=HEADERS).status_code==422


def test_markdown_preserves_code_and_rejects_active_content():
    rendered=render_markdown('## QC\n\n1. **Count** [E1]\n2. [bad](javascript:alert(1))\n\n```html\n<script>x</script>\n```',{'E1'})
    assert '<h2>QC</h2>' in rendered and '<ol>' in rendered and '<strong>Count</strong>' in rendered
    assert 'href="javascript:' not in rendered and '<script>' not in rendered
    assert '<pre><code>&lt;script&gt;x&lt;/script&gt;</code></pre>' in rendered


def test_only_supported_upload_slots_are_required():
    assert file_requirements('P2')['required_uploads']==['protein']
    assert file_requirements('G2')['required_uploads']==['protein','peptide','fasta']
    assert 'Control PQE tables' in file_requirements('G2')['generated_outputs']
