"""Explicit platform contract over the paired limma analysis scripts."""
from functools import lru_cache
from pathlib import Path
import re

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

ROOT = Path(__file__).resolve().parents[1]
PIPELINES = {branch: ROOT / 'pipelines' / 'original' / f'{branch}.py' for branch in ('G2', 'P2')}


def branch_config(branch, config):
    """Record only branch-applicable settings, including for legacy shared drafts."""
    if branch not in PIPELINES:
        raise ValueError('Unknown analysis branch.')
    values = config.model_dump() if isinstance(config, AnalysisConfig) else config
    common = ('protein_samples', 'cv_threshold', 'min_unique_peptides', 'apply_bh')
    specific = ('vehicle',) if branch == 'P2' else ('peptide_samples', 'glycosite_group', 'motif_length')
    return {key: values[key] for key in (*common, *specific) if key in values}


class AnalysisConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    protein_samples: dict[str, str] = Field(default_factory=dict)
    peptide_samples: dict[str, str] = Field(default_factory=dict)
    vehicle: str = 'Vehicle'
    glycosite_group: str = 'N-Glyco'
    cv_threshold: float = Field(default=0.4, gt=0, le=1)
    min_unique_peptides: int = Field(default=1, ge=0, le=10000)
    apply_bh: bool = True
    # Accepted when loading legacy configurations, omitted from all new run snapshots.
    bin_size: int = Field(default=50, ge=1, le=1000000)
    motif_length: int = Field(default=9, ge=3, le=101)

    @field_validator('protein_samples', 'peptide_samples')
    @classmethod
    def safe_names(cls, values):
        if len(values) > 30:
            raise ValueError('At most 30 sample blocks are supported in this local alpha.')
        cleaned = {}
        for key, value in values.items():
            value = value.strip()
            if not re.fullmatch(r'[1-9]\d*', key) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _.-]{0,59}', value):
                raise ValueError('Use numeric Sample IDs and short English sample names without path separators.')
            cleaned[key] = value
        if len(set(x.lower() for x in cleaned.values())) != len(cleaned):
            raise ValueError('Sample names must be unique (case insensitive).')
        return cleaned

    @field_validator('motif_length')
    @classmethod
    def odd_length(cls, value):
        if value % 2 == 0:
            raise ValueError('Motif length must be odd.')
        return value


@lru_cache(maxsize=2)
def definitions(branch):
    """Read explicit native modules. Reference scripts are never executed for inspection."""
    import importlib
    if branch not in PIPELINES:raise ValueError('Unsupported branch')
    science=importlib.import_module('pipelines.native.'+branch.lower()+'.science')
    plotting=importlib.import_module('pipelines.native.'+branch.lower()+'.plotting')
    return {**vars(science),**vars(plotting)}


def inspect_csv(branch, path, slot):
    ns = definitions(branch)
    import csv
    with open(path, encoding='utf-8-sig', newline='') as handle:
        header = next(csv.reader(handle), [])
    if len(header) != len(set(header)):
        raise ValueError('Duplicate CSV column names.')
    df = pd.read_csv(path, nrows=5)
    if df.columns.duplicated().any():
        raise ValueError('Duplicate CSV column names.')
    ns['resolve_column'](df, ns['ACCESSION_CANDIDATES'], 'Accession')
    if slot == 'protein':
        ns['resolve_column'](df, ns['PROTEIN_GROUP_CANDIDATES'], 'Protein Group')
    else:
        ns['resolve_column'](df, ns['PEPTIDE_CANDIDATES'], 'Peptide sequence')
    order, mapping = ns['detect_sample_channel_map'](df)
    if not order:
        raise ValueError('Expected explicit Sample N / TMT126–131 raw reporter columns.')
    return {'columns': list(df.columns), 'samples': [
        {'id': str(s), 'channels': {str(c): name for c, name in mapping[s].items()}}
        for s in order], 'preview_rows': len(df)}


def validate_inputs(branch, config, files):
    required = ('protein', 'peptide', 'fasta') if branch == 'G2' else ('protein',)
    for slot in required:
        if slot not in files or not Path(files[slot]).is_file():
            raise ValueError(f'Missing {slot} file.')
    inspection = {}
    for slot in required:
        if slot == 'fasta':
            with open(files[slot], encoding='utf-8-sig') as handle:
                first = handle.readline().strip()
            if not first.startswith('>'):
                raise ValueError('FASTA must start with a > sequence header.')
            continue
        info = inspect_csv(branch, files[slot], slot)
        mapping = getattr(config, f'{slot}_samples')
        expected = {s['id'] for s in info['samples']}
        if set(mapping) != expected:
            raise ValueError(f'{slot}: map every detected Sample ID exactly once. Expected {sorted(expected)}.')
        inspection[slot] = info
    names = list(config.protein_samples.values())
    if branch == 'P2':
        if len(names) < 2 or config.vehicle not in names:
            raise ValueError('P2 requires a selected Vehicle and at least one treatment condition.')
        # P2 derives filesystem-safe keys. Require distinct derived keys too.
        keys = [definitions(branch)['make_safe_key'](x) for x in names]
        if len(set(keys)) != len(keys):
            raise ValueError('Condition names must also produce distinct safe keys.')
    else:
        controls = [x for x in names if 'control' in x.lower()]
        if controls != ['control']:
            raise ValueError('G2: name exactly one protein sample "control"; other names must not contain "control".')
        if config.glycosite_group not in config.peptide_samples.values():
            raise ValueError('Select a glycosite group present in the peptide sample mapping.')
    return inspection
