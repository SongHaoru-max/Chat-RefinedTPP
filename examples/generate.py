"""Synthetic plumbing fixtures only: NOT experimental or benchmark data."""
from pathlib import Path
import json
import numpy as np
import pandas as pd


def generate(destination=None, skew=False):
    folder = Path(destination or Path(__file__).parent)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261020)
    n = 80
    base = rng.normal(.65, .035, (n, 1)) + rng.normal(0, .008, (n, 3))
    effect = rng.normal(.06, .075, n)
    if skew:
        effect = rng.exponential(.2, n) - .08
    treatment = np.clip(base + effect[:,None] + rng.normal(0,.008,(n,3)), .1, 2)
    proteins, peptides = [], []
    for i in range(n):
        uid = f'SYN{i+1:05d}'
        p2 = {'Protein Group': str(i+1), 'Accession': uid, '#Unique': 2}
        pep = {'Protein Group': str(1000+i), 'Accession': uid, 'Peptide': 'N(+0.98)ASTVK', '#Feature': i+1}
        for sample, ratios in [(1, base), (2, treatment)]:
            denominators = rng.uniform(900,1100,3)
            vals = list(denominators) + list(denominators * ratios[i])
            for channel, value in zip(range(126,132), vals):
                p2[f'Sample {sample} TMT-{channel}'] = value
        for channel, value in zip(range(126,132), [1000.,1100.,900.,1000*treatment[i,0],1100*treatment[i,1],900*treatment[i,2]]):
            pep[f'Sample 1 TMT-{channel}'] = value
        proteins.append(p2)
        peptides.append(pep)
    pd.DataFrame(proteins).to_csv(folder/'p2_protein.csv', index=False)
    pd.DataFrame(proteins).filter(regex=r'^(?!Sample 2)').to_csv(folder/'g2_protein.csv', index=False)
    pd.DataFrame(peptides).to_csv(folder/'g2_peptide.csv', index=False)
    (folder/'g2_sequences.fasta').write_text(''.join(f'>SYN{i+1:05d} Synthetic protein\nMAAANASTVKGGGG\n' for i in range(n)),encoding='utf-8')
    configs = {'P2': {'protein_samples':{'1':'Vehicle','2':'Treatment'}, 'vehicle':'Vehicle'},
               'G2': {'protein_samples':{'1':'control'}, 'peptide_samples':{'1':'N-Glyco'}, 'glycosite_group':'N-Glyco'}}
    (folder/'configs.json').write_text(json.dumps(configs,indent=2),encoding='utf-8')
    return folder


if __name__ == '__main__':
    generate()
