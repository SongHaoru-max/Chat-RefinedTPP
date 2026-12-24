"""Integration regression: platform adapter vs the interactive limma scripts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pandas as pd
import pytest

from backend.contracts import AnalysisConfig, PIPELINES, ROOT
from examples.generate import generate


@pytest.mark.parametrize('skew',[True,False])
@pytest.mark.parametrize('branch',['P2','G2'])
def test_native_matches_original(branch,skew,tmp_path):
    fixtures = generate(tmp_path/'fixture',skew=skew)
    config = AnalysisConfig(**json.loads((fixtures/'configs.json').read_text())[branch])
    dirs = {key:tmp_path/key for key in ['adapter','original']}
    mappings = {}
    for key, folder in dirs.items():
        folder.mkdir()
        files = {'protein':fixtures/f'{branch.lower()}_protein.csv'}
        if branch == 'G2':
            files.update(peptide=fixtures/'g2_peptide.csv',fasta=fixtures/'g2_sequences.fasta')
        mappings[key] = {}
        for slot, path in files.items():
            dest = folder/path.name
            shutil.copyfile(path,dest)
            mappings[key][slot] = str(dest)
    manifest = {'branch':branch,'files':mappings['adapter'],'config':config.model_dump()}
    mpath = dirs['adapter']/'manifest.json'
    mpath.write_text(json.dumps(manifest))
    env = dict(os.environ,MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
    result = subprocess.run([sys.executable,str(ROOT/'backend/runner.py'),str(mpath)],capture_output=True,text=True,env=env,timeout=120)
    assert result.returncode == 0, result.stdout[-3000:]+result.stderr[-3000:]
    f = mappings['original']
    answers = ([f['protein'],'Vehicle','Treatment','1','Vehicle','','0.4','YES'] if branch == 'P2' else
               [f['protein'],'control','1',f['peptide'],f['fasta'],'N-Glyco','9','N-Glyco','0.4','YES'])
    baseline = subprocess.run([sys.executable,str(PIPELINES[branch])],input='\n'.join(answers)+'\n',capture_output=True,text=True,env=env,timeout=120)
    assert baseline.returncode == 0, baseline.stdout[-3000:]+baseline.stderr[-3000:]
    output = 'Branch02_P2_output' if branch == 'P2' else 'Branch06_G2_output'
    metadata_name = 'run_metadata.json' if branch == 'P2' else 'run_parameters.json'
    metadata = json.loads((dirs['adapter']/output/'metadata'/metadata_name).read_text())
    route = metadata.get('analysis_mode',metadata.get('statistical_route'))
    assert route == ('limma_joint_paired' if branch=='P2' else 'limma_paired_right_tailed')
    ide_output = 'Branch06_G2_limma_output' if branch=='G2' else output
    count = 0
    for p in sorted((dirs['adapter']/output/'tables').glob('*.csv')):
        other = dirs['original']/ide_output/'tables'/p.name
        pd.testing.assert_frame_equal(pd.read_csv(p),pd.read_csv(other),check_dtype=False,rtol=1e-12,atol=1e-12)
        count += 1
    assert count > 10
    print(f'\n{branch}: {route}; {count} CSV tables match the original interactive script')
