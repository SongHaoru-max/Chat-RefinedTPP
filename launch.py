"""Start one local API process and its bounded analysis queue."""
from pathlib import Path
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ.setdefault('MPLBACKEND','Agg')
from backend.version import VERSION
from backend.settings import load_local_settings
load_local_settings()
from backend.fs_paths import path_advice

if __name__=='__main__':
    if not (ROOT/'frontend/dist/index.html').is_file():
        raise SystemExit('Frontend missing. Build frontend before launching.')
    from backend.runtime_support import supported_version
    if not supported_version(sys.version_info):raise SystemExit('Python 3.12 or newer required. Run setup first.')
    advice=path_advice(ROOT)
    if advice['warning']:print(advice['warning'],flush=True)
    try: import uvicorn
    except ImportError: raise SystemExit('Dependencies missing. Run setup.bat first.')
    # Check before scheduling the browser: never open a stale server on an occupied port.
    probe=socket.socket()
    try: probe.bind(('127.0.0.1',8000))
    except OSError: raise SystemExit('Port 8000 is occupied. Stop the previous server with Ctrl+C, then retry. No browser was opened.')
    finally: probe.close()
    print(f'Chat-RefinedTPP {VERSION}\nDirectory: {ROOT}\nPython: {sys.executable}\nData: {Path(os.environ.get('REFINEDTPP_DATA_DIR',ROOT/'data')).resolve()}\nURL: http://127.0.0.1:8000\nOne analysis worker; other tasks queue.\nStop with Ctrl+C. Active analyses will be cancelled; queued runs are marked interrupted on next startup.',flush=True)
    def ready():
        for _ in range(40):
            try:
                with urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=1) as r:
                    import json
                    if json.load(r).get('version')==VERSION:
                        webbrowser.open('http://127.0.0.1:8000');return
            except Exception: pass
            time.sleep(.25)
    if '--no-browser' not in sys.argv: threading.Thread(target=ready,daemon=True).start()
    uvicorn.run('backend.app:app',host='127.0.0.1',port=8000,workers=1)
