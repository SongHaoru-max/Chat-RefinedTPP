"""Exercise actual report children under a simulated Windows GBK default."""
import hashlib
import json
from pathlib import Path
import sys
import pytest
from test_platform import module,HEADERS
from test_v041 import ready,provider,terminal


def test_report_children_read_utf8_despite_gbk_default(ready,provider,monkeypatch):
    client,tid,rid,folder,table,add_run=ready
    calls,body=provider
    text='糖位点 ΔRm — 试验组 🧪'
    events=folder/'events.jsonl'
    events.write_text(json.dumps({'type':'warning','stage':'QC','message':text},ensure_ascii=False)+'\n',encoding='utf-8')
    figures=folder/'publication_figures';figures.mkdir()
    (figures/'figure_manifest.json').write_text(json.dumps({'figures':[],'note':text},ensure_ascii=False),encoding='utf-8')
    manifest=folder/'manifest.json';value=json.loads(manifest.read_text(encoding='utf-8'));value['design']['notes']=text
    manifest.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(UnicodeDecodeError):events.read_bytes().decode('gbk')
    wrapper="""import pathlib,runpy
original=pathlib.Path.read_text
def windows_default(self,encoding=None,errors=None):
    return original(self,encoding=encoding or 'gbk',errors=errors)
pathlib.Path.read_text=windows_default
runpy.run_module('backend.report_worker',run_name='__main__')
"""
    monkeypatch.setattr(module.REPORTS,'command',lambda folder,kind,jid:[sys.executable,'-c',wrapper,str(folder),kind,jid])
    original_hash=hashlib.sha256(table.read_bytes()).hexdigest()
    assert client.post(f'/api/runs/{rid}/report',headers=HEADERS).status_code==200
    assert terminal(client,rid)['status']=='succeeded'
    evidence=json.loads((folder/'report_evidence.json').read_text(encoding='utf-8'))
    assert evidence['warnings'][0]['message']==text
    assert client.post(f'/api/runs/{rid}/interpretation',headers=HEADERS).status_code==200
    result=terminal(client,rid,'interpretation')
    assert result['status']=='succeeded',result
    assert calls and 'model_interpretation.md' in [p['path'] for p in client.get('/api/runs/'+rid).json()['artifacts']]
    assert hashlib.sha256(table.read_bytes()).hexdigest()==original_hash


def test_run_api_reads_utf8_under_gbk_default(ready,monkeypatch):
    client,tid,rid,folder,table,add_run=ready
    (folder/'summary.json').write_text(json.dumps({'note':'中文 ΔRm 🧪'},ensure_ascii=False),encoding='utf-8')
    original=Path.read_text
    def windows_default(self,encoding=None,errors=None):
        return original(self,encoding=encoding or 'gbk',errors=errors)
    monkeypatch.setattr(Path,'read_text',windows_default)
    result=client.get('/api/runs/'+rid)
    assert result.status_code==200
    assert result.json()['summary']['note']=='中文 ΔRm 🧪'
