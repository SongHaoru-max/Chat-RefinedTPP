"""Usage: python -m pipelines.cli --branch P2 --config config.json --protein data.csv --output results"""
import argparse
import json
from pipelines.api import run

def main():
    from backend.settings import load_local_settings
    load_local_settings()
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--branch',choices=['P2','G2'],required=True)
    p.add_argument('--config',required=True);p.add_argument('--protein',required=True)
    p.add_argument('--peptide');p.add_argument('--fasta');p.add_argument('--output',required=True)
    a=p.parse_args()
    with open(a.config,encoding='utf-8-sig') as f:cfg=json.load(f)
    result=run(cfg,{k:getattr(a,k) for k in ('protein','peptide','fasta') if getattr(a,k)},a.output,branch=a.branch)
    print(json.dumps(result.to_dict(),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
