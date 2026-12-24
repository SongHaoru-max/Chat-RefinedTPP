"""Create/use a local venv. Stdlib-only and parseable on Python 3.8+ for discovery.
Never installs Python, edits PATH, removes an existing venv or installs globally.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.runtime_support import supported_version
VENV=ROOT/'.venv'
VENV_PY=VENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
PROBE='import json,sys;print(json.dumps({"version":list(sys.version_info[:3]),"executable":sys.executable}))'


def probe(candidate):
    try:
        result=subprocess.run([str(candidate),'-c',PROBE],capture_output=True,text=True,timeout=15)
        data=json.loads(result.stdout.strip())
        return data if result.returncode==0 and supported_version(data['version']) else None
    except (OSError,ValueError,subprocess.SubprocessError):return None


def find_python(explicit=None):
    if explicit:
        candidate=shutil.which(explicit) or explicit
        data=probe(candidate)
        if not data:raise RuntimeError('The selected interpreter must be installed and use Python 3.12 or newer.')
        return data['executable']
    if VENV_PY.exists():
        data=probe(VENV_PY)
        if not data:raise RuntimeError('The existing .venv is invalid or older than Python 3.12. Rename it manually and rerun setup; no files were removed.')
        return str(VENV_PY)
    data=probe(sys.executable)
    if data:return data['executable']
    candidates=[]
    if os.name=='nt' and shutil.which('py'):
        try:
            result=subprocess.run(['py','-0p'],capture_output=True,text=True,timeout=15)
            for line in (result.stdout+'\n'+result.stderr).splitlines():
                match=re.search(r'([A-Za-z]:\\.*python[\d.]*\.exe)\s*$',line,re.I)
                if match:candidates.append(match.group(1))
        except (OSError,subprocess.SubprocessError):pass
    for minor in range(29,11,-1):
        for name in ('python3.'+str(minor),'python3'+str(minor)):
            path=shutil.which(name)
            if path:candidates.append(path)
    for name in ('python3','python'):
        path=shutil.which(name)
        if path:candidates.append(path)
    found=[data for value in dict.fromkeys(candidates) if (data:=probe(value))]
    if found:return max(found,key=lambda x:x['version'])['executable']
    raise RuntimeError('No Python 3.12+ was found. Install it yourself, or pass --python with its full executable path. Existing Python versions can stay installed.')


def run(action,explicit=None,no_browser=False):
    if action=='setup':
        selected=find_python(explicit)
        if VENV_PY.exists() and explicit:
            old=probe(VENV_PY);chosen=probe(selected)
            if not old or old['version'][:2]!=chosen['version'][:2]:
                raise RuntimeError('The existing .venv uses another Python minor version. Rename it manually before switching interpreters.')
        if not VENV_PY.exists():subprocess.run([selected,'-m','venv',str(VENV)],check=True)
        print('Project interpreter: '+str(VENV_PY),flush=True)
        try:
            subprocess.run([str(VENV_PY),'-m','pip','install','-r',str(ROOT/'requirements.txt'),'--find-links',str(ROOT/'vendor/wheels'),'--timeout','120','--retries','3'],check=True,cwd=ROOT)
        except subprocess.CalledProcessError:
            raise RuntimeError('Dependency installation failed. Keep the installer output above. New Python versions/CPU architectures may lack compatible dependencies. Select another installed Python 3.12+ with --python after manually renaming .venv.')
        result=subprocess.run([str(VENV_PY),str(ROOT/'tools/check_environment.py')],cwd=ROOT).returncode
        if result==0:print('Setup complete. Configure .env, then run start.bat or bash start.sh.',flush=True)
        return result
    if not VENV_PY.exists() or not probe(VENV_PY):raise RuntimeError('Project environment missing or below Python 3.12. Run setup first.')
    target={'start':ROOT/'launch.py','check':ROOT/'tools/check_environment.py','backup':ROOT/'tools/backup.py'}[action]
    arguments=['--no-browser'] if action=='start' and no_browser else []
    return subprocess.run([str(VENV_PY),str(target),*arguments],cwd=ROOT).returncode


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['setup','start','check','backup']);parser.add_argument('--python',help='Installed interpreter path for setup')
    parser.add_argument('--no-browser',action='store_true');args=parser.parse_args()
    try:raise SystemExit(run(args.action,args.python,args.no_browser))
    except KeyboardInterrupt:
        # Ctrl+C is also delivered to the foreground server, which handles its own shutdown.
        print('Interrupt received. Check the server terminal for shutdown status.' if args.action=='start' else 'Interrupted.')
        raise SystemExit(130) from None
    except (OSError,RuntimeError,subprocess.CalledProcessError) as exc:print('Setup/start failed: '+str(exc),file=sys.stderr);raise SystemExit(1)
