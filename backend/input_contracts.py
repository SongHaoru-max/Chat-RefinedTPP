"""Upload slots, distinct from scientific intermediate outputs."""
CONTRACTS={
    'P2':{'required_uploads':['protein'],'labels':{'protein':'Protein reporter CSV'},'generated_outputs':['PQE tables','QC tables','figures','reports']},
    'G2':{'required_uploads':['protein','peptide','fasta'],'labels':{'protein':'Protein reporter CSV','peptide':'Enriched peptide reporter CSV','fasta':'Matching UniProt FASTA'},'generated_outputs':['Control PQE tables','Site Groups','QC tables','figures','reports']},
}

def file_requirements(branch=None):
    return CONTRACTS[branch] if branch else CONTRACTS
