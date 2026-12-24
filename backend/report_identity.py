"""Join G2 report identities to exported PQE membership, preserving all ambiguity."""
import csv


def enrich_top_hits(rows,selected,tables):
    member_file=tables/'00_protein_quantitative_entity_member_map.csv'
    members={}
    if member_file.is_file():
        with member_file.open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                key=row.get('protein_quantitative_entity_id','');accession=row.get('uniprot_id','')
                if key and accession:members.setdefault(key,set()).add(accession)
    result=[]
    for original in rows:
        row=dict(original);pqe=row.get('canonical_pqe_id') or row.get('Matched_PQE_ID','')
        row['reference_pqe_member_accessions']=';'.join(sorted(members.get(pqe,()))) or 'Not recorded in exported member map'
        row['reference_pqe_source']=member_file.name if member_file.is_file() else 'Not recorded'
        result.append(row)
    return result,list(dict.fromkeys(selected+['reference_pqe_member_accessions','reference_pqe_source']))
