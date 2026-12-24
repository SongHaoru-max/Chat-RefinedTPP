"""Internal fixed-worker entry point; never exposed as an Agent tool."""
from pathlib import Path
import runpy
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.process_control import child_lifetime_guard
child_lifetime_guard()
if __name__=='__main__':
    mode,target,*arguments=sys.argv[1:]
    allowed_modules={'backend.figures','backend.report_worker'}
    if mode=='module' and target in allowed_modules:
        sys.argv=[target,*arguments];runpy.run_module(target,run_name='__main__')
    elif mode=='script' and Path(target).resolve()==Path(__file__).with_name('runner.py').resolve():
        sys.argv=[target,*arguments];runpy.run_path(target,run_name='__main__')
    else:raise SystemExit('Unsupported internal worker.')
