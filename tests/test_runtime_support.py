"""Minimum Python and project-local environment selection regression."""
from pathlib import Path
import sys
import pytest
from backend.runtime_support import supported_version
from tools import bootstrap


def test_minimum_is_inclusive_without_minor_version_lock():
    for version in [(3,8,0),(3,11,9)]:assert not supported_version(version)
    for version in [(3,12,0),(3,13,1),(3,14,0),(3,15,0)]:assert supported_version(version)


def test_probe_current_and_reject_invalid_interpreter():
    assert bootstrap.probe(sys.executable)['version'][:2]>= [3,12]
    assert bootstrap.probe('/not/a/python') is None


def test_existing_venv_wins_without_changing_system_path(tmp_path,monkeypatch):
    target=tmp_path/'venv-python';target.write_text('placeholder')
    monkeypatch.setattr(bootstrap,'VENV_PY',target)
    monkeypatch.setattr(bootstrap,'probe',lambda p:{'version':[3,13,2],'executable':str(p)} if Path(p)==target else None)
    assert bootstrap.find_python()==str(target)


def test_old_venv_is_not_deleted_or_silently_replaced(tmp_path,monkeypatch):
    target=tmp_path/'venv-python';target.write_text('retain-this')
    monkeypatch.setattr(bootstrap,'VENV_PY',target);monkeypatch.setattr(bootstrap,'probe',lambda _:None)
    with pytest.raises(RuntimeError,match='Rename it manually'):bootstrap.find_python()
    assert target.read_text()=='retain-this'


def test_explicit_interpreter_must_pass_minimum(tmp_path,monkeypatch):
    monkeypatch.setattr(bootstrap,'probe',lambda _:None)
    with pytest.raises(RuntimeError,match='3.12 or newer'):bootstrap.find_python('/custom/python')


def test_non_setup_uses_project_python_and_fixed_entry(tmp_path,monkeypatch):
    target=tmp_path/'venv-python';target.write_text('placeholder')
    monkeypatch.setattr(bootstrap,'VENV_PY',target);monkeypatch.setattr(bootstrap,'probe',lambda _:{'version':[3,14,0],'executable':str(target)})
    calls=[]
    class Completed:returncode=0
    monkeypatch.setattr(bootstrap.subprocess,'run',lambda args,**kw:calls.append(args) or Completed())
    assert bootstrap.run('start',no_browser=True)==0
    assert calls==[[str(target),str(bootstrap.ROOT/'launch.py'),'--no-browser']]
