import json
from unittest.mock import patch
from backend import settings,assistant
from test_platform import module,signup,HEADERS
from fastapi.testclient import TestClient


def isolated(monkeypatch,tmp_path):
    monkeypatch.setattr(settings,'ROOT',tmp_path)
    monkeypatch.setattr(settings,'_LOADED',{})
    monkeypatch.setattr(settings,'_ERROR',None)
    for key in settings.KEYS:
        # Record absence too, so values added by the loader are undone after the test.
        monkeypatch.setenv(key,assistant.os.environ.get(key,''))
        monkeypatch.delenv(key,raising=False)


def test_config_bom_comments_quotes_and_reload(tmp_path,monkeypatch):
    isolated(monkeypatch,tmp_path)
    file=tmp_path/'.env'
    file.write_text('\ufeffREFINEDTPP_ENABLE_LLM=1 # enable\nOPENAI_API_KEY="test#key"\nexport OPENAI_MODEL=deepseek-flash\n',encoding='utf-8')
    settings.load_local_settings()
    assert assistant.available()
    status=settings.configuration_status()
    assert status['ready'] and 'test#key' not in json.dumps(status)
    file.write_text('REFINEDTPP_ENABLE_LLM=0\nOPENAI_API_KEY=new-key\nOPENAI_MODEL=new-model\n')
    settings.load_local_settings()
    assert not assistant.available()
    assert assistant.os.environ['OPENAI_API_KEY']=='new-key'
    file.unlink();settings.load_local_settings()
    assert 'OPENAI_API_KEY' not in assistant.os.environ


def test_wrong_extension_and_process_override_diagnostics(tmp_path,monkeypatch):
    isolated(monkeypatch,tmp_path)
    (tmp_path/'.env.txt').write_text('OPENAI_API_KEY=not-loaded')
    settings.load_local_settings();status=settings.configuration_status()
    assert status['env_txt_exists'] and not status['ready']
    assert any('.env.txt' in t for t in status['issues'])
    (tmp_path/'.env').write_text('REFINEDTPP_ENABLE_LLM=1\nOPENAI_API_KEY=file-secret\nOPENAI_MODEL=deepseek-flash\n')
    monkeypatch.setenv('REFINEDTPP_ENABLE_LLM','0')
    settings.load_local_settings();status=settings.configuration_status()
    assert not status['ready'] and status['environment_overrides']==['REFINEDTPP_ENABLE_LLM']
    assert 'file-secret' not in json.dumps(status)


def test_configuration_endpoints_auth_redaction_reload_and_no_provider_call(tmp_path,monkeypatch):
    isolated(monkeypatch,tmp_path)
    with TestClient(module.app) as client:
        assert client.get('/api/model/config').status_code==401
        signup(client,'configuration-fix')
        with patch.object(assistant.urllib.request,'urlopen',side_effect=AssertionError('must not contact provider')):
            r=client.post('/api/model/test',headers=HEADERS)
            assert r.status_code==422 and 'REFINEDTPP_ENABLE_LLM' in r.text
        (tmp_path/'.env').write_text('REFINEDTPP_ENABLE_LLM=1\nOPENAI_API_KEY=private-test-value\nOPENAI_MODEL=deepseek-flash\nOPENAI_BASE_URL=https://api.deepseek.com\n')
        r=client.post('/api/model/config/reload',headers=HEADERS)
        assert r.status_code==200 and r.json()['ready']
        assert 'private-test-value' not in r.text
        assert client.get('/api/health').json()['assistant']=='model'
        module.CHAT_TASKS.add('mock-active-chat')
        try: assert client.post('/api/model/config/reload',headers=HEADERS).status_code==409
        finally: module.CHAT_TASKS.discard('mock-active-chat')
