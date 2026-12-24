"""Offline installation check. No model calls and no changes to scientific data."""
import importlib
import importlib.metadata
from pathlib import Path
import platform
import shutil
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def check():
    from backend.runtime_support import supported_version
    if not supported_version(sys.version_info):raise RuntimeError('Python 3.12 or newer is required. Run setup first.')
    packages=['fastapi','uvicorn','multipart','pandas','numpy','scipy','matplotlib','seaborn','statsmodels','matplotlib_venn','PIL','langgraph','gemmi','mcp.server.fastmcp','defusedxml']
    for name in packages:importlib.import_module(name)
    from backend.settings import load_local_settings
    load_local_settings()
    from pipelines.native.g2.science import check_limma_runtime
    runtime = check_limma_runtime()
    print('R ' + runtime['r_version'] + ' / limma ' + runtime['limma_version'] + ' moderated fit passed.')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    from backend.fs_paths import io_path
    tmp = tempfile.mkdtemp(prefix='refinedtpp-check-')
    try:
        # Includes Unicode, spaces and a path above MAX_PATH; Windows actually verifies this.
        path=io_path(Path(tmp)/('path '*14)/('路径 '*16)/('nested '*12)/'check.png')
        path.parent.mkdir(parents=True,exist_ok=True)
        fig,ax=plt.subplots();ax.plot([0,1],[0,1])
        with path.open('wb') as f:fig.savefig(f,format='png')
        plt.close(fig)
        with path.open('rb') as f,Image.open(f) as image:assert image.size[0]>0
    finally:
        # Cleanup must use the same Windows extended-path form as PNG IO.
        shutil.rmtree(io_path(tmp))
    print('Environment OK: Python '+platform.python_version()+'; '+platform.system()+' '+platform.machine())
    print('Interpreter: '+sys.executable)
    print('Scientific imports, Unicode/space/long-path PNG IO passed.')

if __name__=='__main__':
    try:check()
    except Exception as exc:print('Environment check failed: '+str(exc));raise SystemExit(1)
