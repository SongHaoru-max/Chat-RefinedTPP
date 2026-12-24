"""Whole-table factual aggregates. Never recomputes normalization, p values or hit flags."""
import csv
import hashlib
from pathlib import Path


def excerpt_indices(columns):
    """Keep the result fields visible even in wide Site Group tables."""
    priority = ("site_group_id", "candidate_sites", "canonical_pqe_id", "candidate_accessions",
                "mapping_status", "protein_quantitative_entity_id", "condition_name",
                "Mean_DeltaRm", "mean_delta_rm", "delta_rm_mean", "delta_rm_rep1", "delta_rm_rep2",
                "delta_rm_rep3", "limma_coefficient", "limma_moderated_t", "limma_df_total",
                "Analysis_method", "analysis_method", "p_value", "FDR_BH", "Significance_metric",
                "Significance_value", "significance_value", "Same_positive_direction_across_reps",
                "Significant", "significant")
    if len(columns) <= 40:
        return list(range(len(columns)))
    first = [columns.index(c) for c in priority if c in columns]
    return list(dict.fromkeys(first + list(range(len(columns)))))[:40]


def table_facts(folder,path,query=''):
    folder=Path(folder).resolve();target=(folder/path).resolve()
    if folder not in target.parents or 'tables' not in target.relative_to(folder).parts or target.suffix.lower() not in ('.csv','.tsv') or not target.is_file():raise ValueError('Choose a result CSV/TSV in the selected run tables.')
    with target.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter='\t' if target.suffix=='.tsv' else ',');columns=reader.fieldnames or []
        flag=next((c for c in ('Significant','significant') if c in columns),None)
        effect=next((c for c in ('Mean_DeltaRm','delta_rm_mean','mean_delta_rm','ΔRm') if c in columns),None)
        selected = [columns[i] for i in excerpt_indices(columns)]
        total=matched=hits=0;direction={'positive':0,'negative':0,'zero':0,'unavailable':0};rows=[];top=[]
        for row in reader:
            total+=1
            if query and query[:200].casefold() not in ' '.join(str(v or '') for v in row.values()).casefold():continue
            matched+=1;is_hit=flag and str(row.get(flag,'')).lower() in ('true','1')
            hits+=bool(is_hit)
            try:value=float(row[effect]) if effect else None
            except (TypeError,ValueError):value=None
            if value is None or value!=value:direction['unavailable']+=1
            else:
                direction['positive' if value>0 else 'negative' if value<0 else 'zero']+=1
                if is_hit:
                    top.append((value,{c:str(row.get(c,'') or '')[:250] for c in selected}));top.sort(key=lambda x:x[0],reverse=True);del top[25:]
            if len(rows)<20:rows.append({c:str(row.get(c,'') or '')[:250] for c in selected})
    return {'path':target.relative_to(folder).as_posix(),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'query':query[:200],
            'table_rows':total,'matching_rows':matched,'final_hits_among_matches':hits if flag else None,'hit_column':flag,'effect_column':effect,
            'direction_counts_among_matches':direction if effect else None,'columns':selected,'rows':rows,'row_excerpt_limit':20,
            'top_final_hits_by_mean_delta':[x[1] for x in top] if flag and effect else None,
            'population':{'unit':'Site Groups' if 'site_group_id' in columns or 'SiteGroupID' in columns else 'PQEs' if 'protein_quantitative_entity_id' in columns else 'exported rows','stage':'Not inferred from table size or filename; consult recorded pipeline metadata.','direction_field':effect,'aggregation_scope':'whole_table' if not query else 'literal_query_matches','positive_mean_is_not_all_replicates_positive':True},
            'scope':'Counts scan the whole table. Search matches raw cell text, not only identifiers. Hit flags are read as exported. Direction counts refer to all matched rows. Top list: final hits first, descending mean DeltaRm, maximum25. Does not infer the reason an absent item was filtered.'}
