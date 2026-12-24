"""Execute native analysis in an isolated process; emit structured stage events."""
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['MPLBACKEND']='Agg'
from pipelines.api import run

def main():
    manifest_path=Path(sys.argv[1]).resolve()
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'));branch=manifest['branch']
    output=Path(manifest['files']['protein']).parent/('Branch02_P2_output' if branch=='P2' else 'Branch06_G2_output')
    def event_sink(event):
        with (manifest_path.parent/'events.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(event,ensure_ascii=False)+'\n');f.flush()
    run(manifest['config'],manifest['files'],output,event_sink,branch=branch)
if __name__=='__main__':main()
