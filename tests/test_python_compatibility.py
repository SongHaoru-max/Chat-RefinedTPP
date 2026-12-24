"""Optional cross-interpreter scientific regression; set REFINEDTPP_COMPARE_PYTHON."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import pandas as pd
import pytest
from backend.contracts import ROOT
from examples.generate import generate


@pytest.mark.skipif(not os.environ.get('REFINEDTPP_COMPARE_PYTHON'),reason='An additional installed Python is needed for cross-version regression.')
@pytest.mark.parametrize('branch',['P2','G2'])
def test_same_inputs_match_across_python_versions(branch,tmp_path):
    alternate=os.environ['REFINEDTPP_COMPARE_PYTHON']
    fixture=generate(tmp_path/'fixture',skew=True)
    config=json.loads((fixture/'configs.json').read_text())[branch]
    results=[]
    for i,python in enumerate((sys.executable,alternate)):
        work=tmp_path/('version'+str(i));work.mkdir()
        inputs={'protein':fixture/(branch.lower()+'_protein.csv')}
        if branch=='G2':inputs.update(peptide=fixture/'g2_peptide.csv',fasta=fixture/'g2_sequences.fasta')
        files={}
        for slot,source in inputs.items():
            destination=work/source.name;shutil.copyfile(source,destination);files[slot]=str(destination)
        manifest=work/'manifest.json';manifest.write_text(json.dumps({'branch':branch,'config':config,'files':files}))
        r=subprocess.run([python,str(ROOT/'backend/runner.py'),str(manifest)],capture_output=True,text=True,timeout=180,env=dict(os.environ,MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
        assert r.returncode==0,r.stdout[-2000:]+r.stderr[-2000:]
        results.append(work/('Branch02_P2_output' if branch=='P2' else 'Branch06_G2_output')/'tables')
    tables=sorted(results[0].glob('*.csv'));assert len(tables)>10
    for left in tables:
        pd.testing.assert_frame_equal(pd.read_csv(left),pd.read_csv(results[1]/left.name),check_dtype=False,rtol=1e-12,atol=1e-12)
    print(branch,':',len(tables),'CSV tables match across the two interpreters')
