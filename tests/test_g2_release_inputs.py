"""G2 preflight and native reader regressions with synthetic inputs."""
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.contracts import AnalysisConfig, ROOT
from backend.preflight import design_report
from pipelines.native.g2 import construct_pqes, map_peptides, normalize_rm


@pytest.fixture
def design(tmp_path):
    files = {'fasta': tmp_path / 'bom.fasta'}
    refs = (ROOT / 'examples/g2_sequences.fasta').read_text(encoding='utf-8-sig')
    files['fasta'].write_text(refs, encoding='utf-8-sig')
    for slot in ['protein', 'peptide']:
        table = pd.read_csv(ROOT / f'examples/g2_{slot}.csv')
        for col in list(table.columns):
            if col.startswith('Sample 1 '):
                table[col.replace('Sample 1 ', 'Sample 2 ')] = table[col]
                table[col] = float('nan')
        files[slot] = tmp_path / f'{slot}.csv'
        table.to_csv(files[slot], index=False)
    config = AnalysisConfig(protein_samples={'1': 'unused', '2': 'control'},
                            peptide_samples={'1': 'other', '2': 'selected'},
                            glycosite_group='selected')
    return config, files


def test_g2_bom_and_unrelated_blocks(design, tmp_path, monkeypatch):
    config, files = design
    report = design_report('G2', config, files)
    assert report['ok'], report['errors']
    assert all(report['files'][slot]['complete_positive_reporter_rows'] == 0
               for slot in ['protein', 'peptide'])
    state = SimpleNamespace()
    monkeypatch.setattr('matplotlib.figure.Figure.savefig', lambda *a, **kw: None)
    for stage in [construct_pqes, normalize_rm, map_peptides]:
        stage(state, config, files, tmp_path / 'run')
    assert state.prot_dict['SYN00001'] == 'MAAANASTVKGGGG'
    assert len(state.prot_dict) == report['files']['fasta']['sequences']


@pytest.mark.parametrize('slot', ['protein', 'peptide'])
def test_g2_missing_selected_channel_still_blocks(design, slot):
    config, files = design
    frame = pd.read_csv(files[slot])
    frame['Sample 2 TMT-129'] = 0
    frame['Sample 1 TMT-129'] = 100
    frame.to_csv(files[slot], index=False)
    report = design_report('G2', config, files)
    assert not report['ok'] and any(s.startswith(slot + ':') for s in report['errors'])


def test_g2_complementary_peptide_rows_defer_to_aggregation(design):
    config, files = design
    p = files['peptide']
    table = pd.read_csv(p)
    table.loc[::2, 'Sample 2 TMT-126'] = 0
    table.loc[1::2, 'Sample 2 TMT-129'] = 0
    table.to_csv(p, index=False)
    report = design_report('G2', config, files)
    assert report['ok'] and any('aggregation' in w for w in report['warnings'])


def test_p2_completeness_still_checks_all_conditions(tmp_path):
    p = tmp_path / 'p2.csv'
    frame = pd.read_csv(ROOT / 'examples/p2_protein.csv')
    frame['Sample 2 TMT-129'] = 0
    frame.to_csv(p, index=False)
    cfg = AnalysisConfig(protein_samples={'1': 'Vehicle', '2': 'Treatment'})
    report = design_report('P2', cfg, {'protein': p})
    assert not report['ok'] and any('complete positive' in s for s in report['errors'])


def test_four_sample_g2_proceeds_without_optional_plot(design, tmp_path, monkeypatch):
    config, files = design
    module = import_module('pipelines.native.g2.construct_pqes')
    monkeypatch.setattr(module, 'from_contents', None)
    monkeypatch.setattr(module, 'UpSet', None)
    table = pd.read_csv(files['protein'])
    for sample in ['3', '4']:
        config.protein_samples[sample] = 'extra' + sample
        for channel in range(126, 132):
            table[f'Sample {sample} TMT-{channel}'] = table[f'Sample 2 TMT-{channel}']
    table.to_csv(files['protein'], index=False)
    state = SimpleNamespace()
    with pytest.warns(RuntimeWarning, match='overlap plot skipped'):
        construct_pqes(state, config, files, tmp_path / 'run')
    assert state.num_samples == 4 and len(state.df_control_complete) > 0
    assert Path(state.tables_dir, '01_control_pqes_complete_quantification.csv').is_file()
