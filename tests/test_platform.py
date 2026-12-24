import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

os.environ['REFINEDTPP_DATA_DIR'] = tempfile.mkdtemp(prefix='refinedtpp-tests-')
from backend import app as module
from backend.contracts import AnalysisConfig, ROOT, definitions

HEADERS = {'X-Requested-With':'RefinedTPP'}


def signup(client, name):
    r = client.post('/api/auth/signup',json={'email':name+'@example.org','password':'test-password-123'},headers=HEADERS)
    assert r.status_code == 200, r.text


def create(client, branch):
    r = client.post('/api/tasks',json={'name':branch+' test','branch':branch},headers=HEADERS)
    assert r.status_code == 200, r.text
    return r.json()['id']


def launch(client,tid):
    review=client.post(f'/api/tasks/{tid}/review',headers=HEADERS)
    if review.status_code!=200:return review
    return client.post(f'/api/tasks/{tid}/runs',json={'review_token':review.json()['token']},headers=HEADERS)


def wait(client, rid):
    end = time.time()+180
    while time.time() < end:
        r = client.get('/api/runs/'+rid).json()
        reports=r.get('report_jobs',{})
        if r['status'] not in module.ACTIVE and r.get('figures_status') not in ('queued','running') and not any(j and j['status'] in ('queued','running') for j in reports.values()):
            return r
        time.sleep(.3)
    raise AssertionError('Analysis timed out')


def test_real_g2_p2_and_security(monkeypatch):
    monkeypatch.setattr(module.assistant, 'available', lambda:False)
    with TestClient(module.app) as client:
        signup(client,'owner')
        other = TestClient(module.app)
        signup(other,'other')
        assert client.post('/api/tasks',json={'name':'x','branch':'P2'}).status_code == 403
        for branch in ['P2','G2']:
            tid = create(client,branch)
            assert other.get('/api/tasks/'+tid).status_code == 404
            # Missing file state is a validation error, not an invented successful run.
            assert launch(client,tid).status_code == 422
            loaded = client.post(f'/api/tasks/{tid}/example',headers=HEADERS)
            assert loaded.status_code == 200, loaded.text
            config = loaded.json()['config']
            assert client.post(f'/api/tasks/{tid}/validate',headers=HEADERS).status_code == 200
            original_command = module.REPORTS.command
            if branch == 'P2':
                def fail_report(folder,kind,jid):
                    return [sys.executable,'-c','raise SystemExit(1)'] if kind=='facts' else original_command(folder,kind,jid)
                monkeypatch.setattr(module.REPORTS, 'command', fail_report)
            r = launch(client,tid)
            assert r.status_code == 200, r.text
            rid = r.json()['id']
            assert launch(client,tid).status_code == 409
            assert client.patch(f'/api/tasks/{tid}',json={'deleted':True},headers=HEADERS).status_code == 409
            # Draft edits after submission cannot change a queued/running snapshot.
            changed = dict(config, cv_threshold=.6)
            assert client.put(f'/api/tasks/{tid}/config',json=changed,headers=HEADERS).status_code == 200
            manifest = json.loads((module.run_path(rid)/'manifest.json').read_text())
            assert manifest['config']['cv_threshold'] == .4
            if branch == 'P2':
                assert not {'peptide_samples','glycosite_group','motif_length'} & manifest['config'].keys()
                assert manifest['config']['vehicle'] == 'Vehicle'
            else:
                assert 'vehicle' not in manifest['config']
                assert manifest['config']['glycosite_group'] == 'N-Glyco'
            assert other.get('/api/runs/'+rid).status_code == 404
            assert other.get(f'/api/runs/{rid}/download').status_code == 404
            result = wait(client,rid)
            if branch == 'P2':
                assert result['status'] == 'report_failed', result['log'][-3000:]
                assert result['analysis_status'] == 'succeeded'
                assert any(x['path'].endswith('16_run_completion_summary.csv') for x in result['artifacts'])
                monkeypatch.setattr(module.REPORTS, 'command', original_command)
                assert client.post(f'/api/runs/{rid}/report',headers=HEADERS).status_code == 200
                result = wait(client,rid)
            assert result['status'] == 'succeeded', result['log'][-8000:]
            assert result['analysis_status'] == result['report_status'] == 'succeeded'
            assert result['summary']['statistical_route']
            preview = next(x['path'].split('/')[-1] for x in result['artifacts'] if x['path'].startswith('previews/'))
            assert client.get(f'/api/runs/{rid}/preview',params={'name':preview}).headers['content-type'] == 'image/png'
            assert other.get(f'/api/runs/{rid}/preview',params={'name':preview}).status_code == 404
            assert client.get(f'/api/runs/{rid}/download',params={'path':'../../platform.sqlite3'}).status_code == 404
            # The complete archive waits for independently queued figures.
            deadline=time.time()+120
            while time.time()<deadline:
                state=client.get('/api/runs/'+rid).json()
                if state['figures_status'] not in ('queued','running'):break
                time.sleep(.25)
            assert state['figures_status']=='succeeded',state.get('figures_error')
            download = client.get(f'/api/runs/{rid}/download')
            assert download.status_code == 200
            archive = zipfile.ZipFile(io.BytesIO(download.content))
            assert 'report.html' in archive.namelist()
            assert 'manifest.json' in archive.namelist()
            report_text = archive.read('report.html').decode()
            if branch == 'P2':
                assert 'motif_length' not in report_text and 'glycosite_group' not in report_text
                # Rebuilding a legacy report must not rewrite its historical manifest.
                legacy = dict(manifest, config=config)
                before = (module.run_path(rid)/'manifest.json').read_bytes()
                module.build_report(module.run_path(rid), legacy)
                assert 'motif_length' not in (module.run_path(rid)/'report.html').read_text()
                assert (module.run_path(rid)/'manifest.json').read_bytes() == before
            # Each run records the exact reference version shipped in this package.
            original_hash = hashlib.sha256((ROOT/f'pipelines/original/{branch}.py').read_bytes()).hexdigest()
            assert manifest['pipeline_sha256'] == original_hash
            reply = client.post(f'/api/tasks/{tid}/chat',json={'text':'Explain my results'},headers=HEADERS)
            assert reply.status_code == 200
            assert result['summary']['statistical_route'] in reply.json()['content']
            assert client.patch(f'/api/tasks/{tid}',json={'name':'Renamed task','deleted':True},headers=HEADERS).status_code == 200
            assert client.get('/api/tasks/'+tid).status_code == 404
            assert client.patch(f'/api/tasks/{tid}',json={'deleted':False},headers=HEADERS).status_code == 200
            assert client.get('/api/tasks/'+tid).json()['name'] == 'Renamed task'
            print(f'\n{branch}: {result["summary"]["statistical_route"]}; {len(result["artifacts"])} artifacts')
        # Bad uploads never replace a valid prior input.
        tid = create(client,'P2')
        r = client.post(f'/api/tasks/{tid}/files/protein',files={'file':('bad.csv',b'Accession,Protein Group\nA,1\n','text/csv')},headers=HEADERS)
        assert r.status_code == 422
        assert client.get('/api/tasks/'+tid).json()['files'] == {}
        # Cancellation can race with worker pickup; both states must end cancelled.
        client.post(f'/api/tasks/{tid}/example',headers=HEADERS)
        r = launch(client,tid)
        rid = r.json()['id']
        client.post(f'/api/runs/{rid}/cancel',headers=HEADERS)
        assert wait(client,rid)['status'] == 'cancelled'
        # Logout invalidates the server-side token.
        assert client.post('/api/logout',headers=HEADERS).status_code == 200
        assert client.get('/api/me').status_code == 401


def test_normality_diagnostics_both_sides():
    import numpy as np
    rng = np.random.default_rng(42)
    for branch in ['G2','P2']:
        gate = definitions(branch)['assess_distribution_normality']
        assert bool(gate(rng.normal(0,1,200),alpha=.05)[0])
        assert not bool(gate(rng.exponential(1,200),alpha=.05)[0])


def test_optional_model_tool_loop_is_read_only(monkeypatch):
    from backend import assistant
    requests = []
    replies = [
        {'output':[{'type':'function_call','name':'get_analysis_context','arguments':'{}','call_id':'test-call'}]},
        {'output':[{'type':'message','content':[{'type':'output_text','text':'The recorded run is complete.'}]}]}
    ]
    def mock_urlopen(req,timeout):
        requests.append(json.loads(req.data))
        return io.BytesIO(json.dumps(replies.pop(0)).encode())
    monkeypatch.setenv('OPENAI_API_KEY','not-a-real-key')
    monkeypatch.setenv('OPENAI_MODEL','configured-model')
    monkeypatch.setattr(assistant.urllib.request,'urlopen',mock_urlopen)
    answer,trace = assistant.respond([], 'Explain this run', {'branch':'G2','latest_run':{'status':'succeeded'}})
    assert trace == ['get_analysis_context','get_analysis_context']
    assert 'complete' in answer
    assert all(r['store'] is False for r in requests)
    assert 'tool_choice' not in requests[0]
    assert '"branch": "G2"' in requests[0]['instructions']
    assert not any(x.get('type')=='function_call' for x in requests[0]['input'])
    assert len(requests[0]['tools']) == 1
    assert requests[0]['tools'][0]['name'] == 'get_analysis_context'
    assert json.loads(requests[1]['input'][-1]['output'])['branch'] == 'G2'
