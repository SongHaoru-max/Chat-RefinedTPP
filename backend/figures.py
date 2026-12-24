"""Publication figures from frozen result tables; never recompute statistical inference.
Style follows ChenLiu-1996/figures4papers scientific-figure-making.
Run: python -m backend.figures /absolute/run/directory
"""
import hashlib
import json
import re
import sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde
import statsmodels.api as sm
import textwrap
from matplotlib_venn import venn2, venn3

STYLE_VERSION='0.3.3'
COLORS={'positive':'#B64342','negative':'#0F4D92','neutral':'#CFCECE','reference':'#3775BA'}


def apply_publication_style():
    installed={f.name for f in font_manager.fontManager.ttflist}
    fonts=[f for f in ('Arial','Helvetica','DejaVu Sans') if f in installed]
    plt.rcParams.update({'font.family':fonts or ['sans-serif'],'font.size':13,'axes.linewidth':1.6,
        'axes.spines.top':False,'axes.spines.right':False,'legend.frameon':False,
        'svg.fonttype':'none','pdf.fonttype':42,'figure.facecolor':'white','axes.facecolor':'white',
        'xtick.direction':'out','ytick.direction':'out','savefig.dpi':300})


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def top_site_hits(frame, significance, effect_column):
    """Final hit membership precedes mean-effect ranking; never fill with non-hits."""
    return frame.loc[significance].sort_values(effect_column,ascending=False,kind='stable').head(25)


def volcano_views(df, x, selected, sig, branch, bh, stem):
    """Plot the frozen statistic first. A raw-p view does not reclassify any row."""
    selected_mask=np.isfinite(x)&np.isfinite(selected)&selected.between(0,1)
    def draw(p,raw_view=False):
        adjusted=bh and not raw_view
        mask=selected_mask & np.isfinite(p) & p.between(0,1)
        fig,ax=plt.subplots(figsize=(6.8,5.4))
        groups=[(~sig,COLORS['neutral'],'Not significant'),(sig&(x>0),COLORS['positive'],'Significant positive')]
        if branch=='P2': groups.append((sig&(x<0),COLORS['negative'],'Significant negative'))
        for select,color,label in groups:
            m=mask&select
            ax.scatter(x[m],-np.log10(p[m].clip(lower=1e-300)),s=15,alpha=.65,color=color,edgecolors='none',label=f'{label} (n={int(m.sum())})',rasterized=True)
        if not raw_view:
            ax.axhline(-np.log10(.05),color='#767676',lw=1,ls='--')
        for t in ([.1,-.1] if branch=='P2' else [.1]): ax.axvline(t,color='#767676',lw=1,ls='--')
        title='P2 · '+stem.replace('11_pqe_significance_','').replace('_',' ') if branch=='P2' else 'G2 · Site Groups'
        if raw_view: title='G2 · Raw p values, BH-based calls'
        ax.set(xlabel='Mean ΔRm',ylabel='−log₁₀(BH-FDR)' if adjusted else '−log₁₀(raw p)',title=title)
        ax.legend(fontsize=9,loc='best')
        note='Colors follow the final significance flags, including effect and direction criteria.'
        if raw_view:
            note='The vertical axis shows unadjusted one-sided p values. Colors retain the original BH-FDR, effect and direction criteria. No raw p cutoff is applied.'
        elif adjusted and branch=='G2' and mask.any():
            smallest=p[mask].min()
            n=int((p[mask]==smallest).sum())
            if n>1:
                note=f'{n} site groups share the smallest BH-FDR ({smallest:.5g}). Equal adjusted values appear at the same height. '+note
        if (p[mask]<1e-300).any(): note+=' Values below 1e-300 are displayed at 1e-300.'
        return fig,note
    yield ('volcano_'+stem,*draw(selected))
    if branch=='G2' and bh and 'p_value' in df and selected_mask.any():
        raw=pd.to_numeric(df['p_value'],errors='coerce')
        if (np.isfinite(raw[selected_mask]) & raw[selected_mask].between(0,1)).all():
            yield ('volcano_raw_p_BH_calls',*draw(raw,True))



def render(run_dir):
    run_dir=Path(run_dir).resolve()
    manifest=json.loads((run_dir/'manifest.json').read_text(encoding='utf-8'))
    branch=manifest['branch']; cfg=manifest['config']
    output=run_dir/'inputs'/('Branch02_P2_output' if branch=='P2' else 'Branch06_G2_output')
    tables=output/'tables'; dest=run_dir/'publication_figures';dest.mkdir(exist_ok=True)
    previews=run_dir/'previews';previews.mkdir(exist_ok=True)
    record={'style_version':STYLE_VERSION,'renderer_sha256':digest(Path(__file__)),'run_id':manifest['run_id'],'branch':branch,'source':'frozen result tables',
            'style_reference':'https://github.com/ChenLiu-1996/figures4papers/tree/main/scientific-figure-making',
            'figures':[],'limitations':[]}
    if manifest.get('provenance_note'): record['limitations'].append(manifest['provenance_note'])
    apply_publication_style()
    def save(fig,name,source,note):
        fig.tight_layout(pad=1.6)
        for ext in ('pdf','tiff','png'):
            temp=dest/f'{name}.{ext}.tmp'
            fig.savefig(temp,format=ext,bbox_inches='tight',pad_inches=.12)
            temp.replace(dest/f'{name}.{ext}')
        temp=previews/f'publication_{name}.png.tmp'
        fig.savefig(temp,format='png',dpi=140,bbox_inches='tight')
        temp.replace(previews/f'publication_{name}.png')
        plt.close(fig)
        record['figures'].append({'name':name,'source_table':str(source.relative_to(run_dir)),
                                 'source_sha256':digest(source),'note':note})
    # The selected statistic and final significance flags are authoritative.
    paths=sorted(tables.glob('11_pqe_significance_*.csv')) if branch=='P2' else sorted(tables.glob('*site_groups_significance*.csv'))
    for path in paths:
        df=pd.read_csv(path)
        xcol='mean_delta_rm' if branch=='P2' else next((c for c in ('Mean_DeltaRm','delta_rm_mean','ΔRm') if c in df),None)
        ycol='significance_value' if branch=='P2' else 'Significance_value'
        scol='significant' if branch=='P2' else 'Significant'
        # Some P2 versions use selected_significance; never silently substitute raw p for FDR.
        if ycol not in df:
            ycol=next((c for c in ('selected_significance_value','FDR_BH' if cfg['apply_bh'] else 'p_value','fdr_bh' if cfg['apply_bh'] else 'p_value') if c in df),None)
        if not xcol or not ycol or scol not in df:
            record['limitations'].append(f'{path.name}: unsupported significance schema; omitted.');continue
        x=pd.to_numeric(df[xcol],errors='coerce');p=pd.to_numeric(df[ycol],errors='coerce')
        mask=np.isfinite(x)&np.isfinite(p)&(p>=0)&(p<=1)
        sig=df[scol].astype(str).str.lower().isin(('true','1'))
        for name,fig,note in volcano_views(df,x,p,sig,branch,cfg['apply_bh'],path.stem):
            save(fig,name,path,note)

        values=x[np.isfinite(x)]
        fig,ax=plt.subplots(figsize=(6.8,4.8))
        density=branch=='P2'
        ax.hist(values,bins=30,density=density,color=COLORS['reference'],alpha=.72,edgecolor='white',linewidth=.5)
        if len(values)>2 and values.nunique()>1:
            grid=np.linspace(values.min(),values.max(),300)
            try:
                kde=gaussian_kde(values)(grid)
                if not density: kde=kde*len(values)*(values.max()-values.min())/30
                ax.plot(grid,kde,color=COLORS['reference'],lw=1.8)
            except (ValueError,np.linalg.LinAlgError):pass
        ax.set(xlabel='Mean ΔRm',ylabel='Density' if density else 'Count',title=f'{branch} · tested population (n={len(values)})')
        save(fig,'delta_distribution_'+path.stem,path,'Same finite tested mean ΔRm population as original normality plot; 30-bin histogram and visualization-only KDE, no inference recomputed.')
        for kind in ('qq','pp'):
            if len(values)<2 or values.nunique()<2:
                record['limitations'].append(f'{path.name}: {kind} omitted for fewer than two distinct finite values.');continue
            fig,ax=plt.subplots(figsize=(5.5,5.2))
            if kind=='qq': sm.qqplot(values.to_numpy(),line='s',ax=ax)
            else:sm.ProbPlot(values.to_numpy()).ppplot(line='45',ax=ax)
            for i,line in enumerate(ax.lines):
                line.set_color(COLORS['reference'] if i==0 else COLORS['positive'])
                if i==0:line.set_markersize(3.3);line.set_alpha(.5)
                else:line.set_linewidth(1.4)
            ax.set_title(f'{branch} · {"Q–Q" if kind=="qq" else "P–P"} plot (n={len(values)})')
            save(fig,kind+'_'+path.stem,path,'Same finite mean ΔRm population and statsmodels plotting convention as original. Reference line is descriptive; statistical routing is not recalculated.')
        if branch=='G2' and ('paired_t' in path.name or 'limma' in path.name):
            hits=top_site_hits(df,sig,xcol)
            if hits.empty: record['limitations'].append('No final significant Site Groups: Top hit plot omitted; non-hits are not used to fill panels.')
            columns=['matched_pqe_rm_rep1_norm','matched_pqe_rm_rep2_norm','matched_pqe_rm_rep3_norm','site_group_rm_rep1_norm','site_group_rm_rep2_norm','site_group_rm_rep3_norm']
            if len(hits) and all(c in df for c in columns):
                ncols=min(5,len(hits));nrows=int(np.ceil(len(hits)/ncols))
                fig,axes=plt.subplots(nrows,ncols,figsize=(4.3*ncols,4.5*nrows),squeeze=False)
                for ax,(_,row) in zip(axes.flat,hits.iterrows()):
                    ref=row[columns[:3]].to_numpy(dtype=float);site=row[columns[3:]].to_numpy(dtype=float)
                    boxes=ax.boxplot([ref,site],positions=[1,2],widths=.38,showfliers=False,patch_artist=True,medianprops={'color':'#272727','linewidth':1.4})
                    for patch,color in zip(boxes['boxes'],(COLORS['reference'],COLORS['positive'])):patch.set_facecolor(color);patch.set_alpha(.22)
                    for i,marker in enumerate(('o','s','^')):
                        ax.plot([1,2],[ref[i],site[i]],color='#b0b0b0',lw=.9,zorder=1)
                        for xx,yy,color in ((1,ref[i],COLORS['reference']),(2,site[i],COLORS['positive'])):
                            ax.scatter(xx,yy,marker=marker,s=28,color=color,edgecolors='white',linewidths=.35,zorder=3)
                    label=str(row.get('candidate_sites',row.get('site_group_id','Site Group')))
                    ax.set_title(textwrap.fill(label,36),fontsize=10,pad=28)
                    ax.text(.5,1.02,f'{"BH-FDR" if cfg["apply_bh"] else "p"} = {row[ycol]:.2e}',ha='center',transform=ax.transAxes,fontsize=10)
                    ax.set(xticks=[1,2],xticklabels=['Matched PQE','Site Group'],ylabel='Normalized Rm')
                    ax.tick_params(labelsize=10)
                for ax in axes.flat[len(hits):]:ax.set_axis_off()
                fig.suptitle(f'Top {len(hits)} significant Site Groups · ranked by mean ΔRm',fontsize=13,y=1.02)
                save(fig,'top_sites_paired_rm',path,'Same final Significant filter and descending mean ΔRm ranking as original Top25; all 3 measured pairs shown. Lines connect matched BRs; boxes are descriptive. Full site labels wrapped rather than truncated.')
    # Metrics are already calculated by the original branch.
    metrics=sorted(tables.glob('07_pqe_full_metrics_before_global_cv_subset.csv')) if branch=='P2' else sorted(tables.glob('11_nglycosite_site_groups_delta_rm.csv'))
    for path in metrics:
        df=pd.read_csv(path)
        cvcols=[c for c in df if ((c.startswith('raw_rm_cv__') or c.startswith('CV__')) or c.endswith('_raw_cv') or c in ('CV','Rm_CV','Matched_PQE_CV','CV_Rm','Site_Group_CV')) and pd.api.types.is_numeric_dtype(df[c])]
        if not cvcols: cvcols=[c for c in df if 'CV' in c and pd.api.types.is_numeric_dtype(df[c]) and not c.startswith('STAT')][:5]
        for c in cvcols:
            values=pd.to_numeric(df[c],errors='coerce');values=values[np.isfinite(values)].sort_values(ascending=False).reset_index(drop=True)
            if values.empty:continue
            fig,ax=plt.subplots(figsize=(6.3,4.7))
            ax.scatter(np.arange(1,len(values)+1),values,s=13,alpha=.55,color=COLORS['reference'],edgecolors='none',rasterized=True)
            if cfg.get('cv_threshold') is not None:ax.axhline(cfg['cv_threshold'],ls='--',lw=1,color=COLORS['positive'])
            label=c.replace('raw_rm_cv__','').replace('site_group_rm_raw_cv','Eligible Site Groups').replace('_',' ')
            ax.set(xlabel='Rank by raw-Rm CV (high → low)',ylabel='Raw-Rm CV',title=label)
            ax.set_ylim(bottom=0)
            ax.text(.97,.95,f'n = {len(values)}\n≤30%: {(values<=.3).mean()*100:.1f}%\n≤40%: {(values<=.4).mean()*100:.1f}%',transform=ax.transAxes,ha='right',va='top',fontsize=10)
            save(fig,'cv_rank_'+re.sub(r'\W+','_',c),path,'Original CV rank-scatter encoding and descending order retained. Percentages use this exact table population; threshold from frozen configuration.')
    def additional_source(path):
        record['figures'][-1].setdefault('additional_sources',[]).append({'path':str(path.relative_to(run_dir)),'sha256':digest(path)})

    def rank_cv(path,col,title,name):
        frame=pd.read_csv(path);values=pd.to_numeric(frame[col],errors='coerce');values=values[np.isfinite(values)].sort_values(ascending=False).reset_index(drop=True)
        fig,ax=plt.subplots(figsize=(6.3,4.7))
        ax.scatter(np.arange(1,len(values)+1),values,s=13,alpha=.55,color=COLORS['reference'],edgecolors='none',rasterized=True)
        if cfg.get('cv_threshold') is not None:ax.axhline(cfg['cv_threshold'],ls='--',lw=1,color=COLORS['positive'])
        ax.set(xlabel='Rank by raw-Rm CV (high → low)',ylabel='Raw-Rm CV',title=title,ylim=(0,None))
        ax.text(.97,.95,f'n = {len(values)}\n≤30%: {(values<=.3).mean()*100:.1f}%\n≤40%: {(values<=.4).mean()*100:.1f}%',transform=ax.transAxes,ha='right',va='top',fontsize=10)
        save(fig,name,path,'Same original rank-CV population and descending order. Descriptive fractions only; inference unchanged.')

    if branch in ('P2','G2'):
        rawpath=run_dir/'inputs/protein.csv'
        memberpath=tables/'00_protein_quantitative_entity_member_map.csv'
        if rawpath.is_file() and memberpath.is_file():
            from backend.contracts import inspect_csv, definitions
            raw=pd.read_csv(rawpath);member=pd.read_csv(memberpath)
            if branch=='P2': unique_col=definitions(branch)['detect_unique_col'](raw)
            else:
                lookup={re.sub(r'\s+','',str(c)).casefold():c for c in raw}
                unique_col=next((lookup[key] for candidate in ('#Unique','#Unique Peptides','Unique') if (key:=re.sub(r'\s+','',candidate).casefold()) in lookup),None)
            pass_rows=set(raw.index if unique_col is None else raw.index[pd.to_numeric(raw[unique_col],errors='raise')>=cfg['min_unique_peptides']])
            eligible=set(member.loc[member.source_row_index.isin(pass_rows),'protein_quantitative_entity_id'].astype(str))
            sets=[];labels=[]
            for sample in inspect_csv(branch,rawpath,'protein')['samples']:
                data=raw[list(sample['channels'].values())].apply(pd.to_numeric,errors='raise')
                any_positive=(np.isfinite(data)&(data>0)).any(axis=1)
                ids=set(member.loc[member.source_row_index.isin(set(raw.index[any_positive])),'protein_quantitative_entity_id'].astype(str))&eligible
                sets.append(ids);labels.append(cfg['protein_samples'][sample['id']])
            if len(sets)>=2:
                if len(sets)<=3:
                    fig,ax=plt.subplots(figsize=(6.7,5.5))
                    if len(sets)==3:venn3(sets,set_labels=labels,set_colors=('#3775BA','#42949E','#CFCECE'),alpha=.5,ax=ax)
                    else:venn2(sets,set_labels=labels,set_colors=('#3775BA','#CFCECE'),alpha=.5,ax=ax)
                    ax.set_title('Quantified PQEs · ≥1 positive reporter per condition',fontsize=12)
                else:
                    # Exact membership intersections; neutral gray matrix, without dropping rare sets.
                    from collections import Counter
                    memberships=Counter(tuple(i for i,ss in enumerate(sets) if entity in ss) for entity in set.union(*sets))
                    items=sorted(memberships.items(),key=lambda kv:(-kv[1],kv[0]))
                    fig,(top,bottom)=plt.subplots(2,1,figsize=(max(8,len(items)*.34),5+len(sets)*.25),sharex=True,gridspec_kw={'height_ratios':[3,2]})
                    bars=top.bar(range(len(items)),[v for _,v in items],color=COLORS['reference']);top.bar_label(bars,fontsize=8,padding=3)
                    top.set(ylabel='Intersection PQEs',title='Quantified PQEs · exact condition intersections');top.margins(y=.15)
                    for col,(indices,_) in enumerate(items):
                        bottom.scatter([col]*len(sets),range(len(sets)),color='#e2e2e2',s=20)
                        bottom.scatter([col]*len(indices),indices,color='#4D4D4D',s=24)
                        if len(indices)>1:bottom.plot([col,col],[min(indices),max(indices)],color='#4D4D4D',lw=1.2)
                    bottom.set(yticks=range(len(sets)),yticklabels=labels,xticks=[],ylim=(len(sets)-.5,-.5))
                    bottom.spines[['left','bottom']].set_visible(False)
                common=len(set.intersection(*sets));complete_path=tables/('02_all_conditions_pqes_complete_quantification.csv' if branch=='P2' else '02_all_samples_pqes_complete_quantification.csv');complete=len(pd.read_csv(complete_path))
                fig.text(.5,.01,f'All-channel complete: {complete:,} / {common:,} common PQEs ({complete/common:.1%})' if common else 'No common quantified PQEs',ha='center',fontsize=10)
                save(fig,'pqe_quantification_overlap',memberpath,'Original per-condition quantified-any sets, after unique-peptide eligibility. Footer separately states all-channel completeness relative to the common quantified set. Sets rebuilt from frozen raw rows and member mapping, not inferred from complete-only tables.')
                additional_source(rawpath)
                drawdata=dest/'quantification_sets.json';drawdata.write_text(json.dumps(dict(zip(labels,[sorted(s) for s in sets])),indent=2))
        else:record['limitations'].append(f'{branch} overlap requires frozen protein input and PQE member map; omitted when absent.')

    if branch=='G2':
        logpath=run_dir/'execution.log'
        if logpath.is_file():
            pairs=re.findall(r'Bin count (\d+): (\d+) significant Site Groups',logpath.read_text(encoding='utf-8',errors='replace'))
            if pairs:
                from scipy.interpolate import make_interp_spline
                points=sorted((int(x),int(y)) for x,y in pairs)
                xx,yy=map(np.array,zip(*points))
                fig,ax=plt.subplots(figsize=(6.8,4.8));ax.scatter(xx,yy,color=COLORS['reference'],label='Observed counts')
                if len(set(xx))>=4:
                    grid=np.linspace(xx.min(),xx.max(),300);ax.plot(grid,make_interp_spline(xx,yy,k=3)(grid),color=COLORS['positive'],label='Descriptive spline')
                ax.set(xlabel='Bin count',ylabel='Significant Site Groups',title='Normal-route bin-count sweep');ax.legend(fontsize=10)
                save(fig,'significant_sites_vs_bin_count',logpath,'Counts read verbatim from frozen execution log; no bin inference recomputed. Spline is descriptive, matching original plot convention.')
        extra_cv=[('08_nglycosite_site_groups_rm_raw_cv_'+cfg.get('glycosite_group','N-Glyco')+'_complete.csv','site_group_rm_raw_cv','Complete Site Groups','cv_rank_complete_site_groups'),('09_control_pqes_rm_summary_site_matched.csv','protein_pqe_rm_raw_cv','Matched PQEs','cv_rank_matched_pqes'),('10_control_pqes_rm_summary_complete.csv','protein_pqe_rm_raw_cv','Complete control PQEs','cv_rank_complete_pqes')]
        for filename,col,title,name in extra_cv:
            path=tables/filename
            if path.is_file():rank_cv(path,col,title,name)
        eligible_path=tables/'11_nglycosite_site_groups_delta_rm.csv';pqe_path=tables/'09_control_pqes_rm_summary_site_matched.csv'
        if eligible_path.is_file() and pqe_path.is_file():
            sites=pd.read_csv(eligible_path);pqes=pd.read_csv(pqe_path)
            cvmap=pqes.set_index('protein_quantitative_entity_id')['protein_pqe_rm_raw_cv']
            x=sites['site_group_rm_raw_cv'];y=sites.canonical_pqe_id.map(cvmap);finite=np.isfinite(x)&np.isfinite(y)
            fig,ax=plt.subplots(figsize=(5.8,5.2))
            ax.scatter(x[finite],y[finite],s=13,alpha=.45,color=COLORS['reference'],edgecolors='none',rasterized=True)
            cutoff=cfg.get('cv_threshold')
            if cutoff is not None:
                ax.axvline(cutoff,color='#767676',ls='--',lw=1);ax.axhline(cutoff,color='#767676',ls='--',lw=1)
            ax.set(xlabel='Site Group · raw-Rm CV',ylabel='Matched PQE · raw-Rm CV',title=f'Joint CV QC · n = {int(finite.sum())}')
            save(fig,'joint_cv_qc',eligible_path,'Same pre-CV eligible Site Group population as original scatter. Matched PQE CV mapped by canonical_pqe_id; no replicate filtering or statistical inference recomputed.')
            additional_source(pqe_path)
            counts=sites.groupby('canonical_pqe_id').site_group_id.nunique();capped=counts.map(lambda n:str(n) if n<=5 else '>5').value_counts().reindex(['1','2','3','4','5','>5']).dropna()
            fig,ax=plt.subplots(figsize=(6.4,4.8));bars=ax.barh(capped.index,capped.values,color=COLORS['reference'],edgecolor='#272727',linewidth=.7)
            ax.bar_label(bars,padding=5,fontsize=11);ax.set(xlabel='PQE count',ylabel='Eligible Site Groups per matched PQE',title='Site Group distribution across matched PQEs');ax.set_xlim(0,capped.max()*1.18)
            save(fig,'pqe_site_group_distribution',eligible_path,'Same canonical-PQE grouping, unique Site Group counts and >5 cap as original distribution figure.')
        status_path=tables/'06_nglycosite_site_groups.csv'
        if status_path.is_file():
            sites=pd.read_csv(status_path)
            if 'protein_reference_status' in sites:
                counts=sites.protein_reference_status.value_counts();fig,ax=plt.subplots(figsize=(8.2,4.8))
                bars=ax.barh([t.replace('_',' ') for t in counts.index],counts.values,color=[COLORS['reference'] if t=='unique_pqe' else COLORS['neutral'] for t in counts.index],edgecolor='#272727',linewidth=.7)
                ax.bar_label(bars,padding=5,fontsize=10);ax.set(xlabel='Site Group count',title='Protein-reference resolution',xlim=(0,counts.max()*1.2))
                save(fig,'protein_reference_status',status_path,'Same all-Site-Group reference-resolution counts as original. Blue: unique PQE reference; gray: other statuses.')
        control_path=tables/'01_control_pqes_complete_quantification.csv';reference_path=tables/'07b_nglycosite_site_groups_reference_qc.csv'
        if control_path.is_file() and reference_path.is_file():
            controls=pd.read_csv(control_path);refs=pd.read_csv(reference_path)
            a=set(controls.protein_quantitative_entity_id.astype(str));b=set(refs.loc[refs.protein_reference_status.eq('unique_pqe'),'canonical_pqe_id'].astype(str))
            fig,ax=plt.subplots(figsize=(6.8,5.2));diagram=venn2([a,b],set_labels=['Control PQEs','Site-linked PQEs'],set_colors=('#3775BA','#CFCECE'),alpha=.55,ax=ax)
            for label in diagram.set_labels:
                if label is not None:label.set_fontsize(11)
            fig.text(.5,.01,'Complete control PQEs vs unique references of complete Site Groups',ha='center',fontsize=9)
            ax.set_title('Protein-reference overlap · PQE sets',fontsize=12)
            save(fig,'pqe_reference_overlap',control_path,'Same PQE sets as original Venn: complete controls vs unique structural references of complete Site Groups. Both sets count PQEs, not Site Groups.')
            additional_source(reference_path)
        allpep_path=output/'intermediate/all_peptide_quantitative_evidence_qc.csv';glyco_path=tables/'05_n_glycopeptide_evidence_with_intensity.csv'
        if allpep_path.is_file() and glyco_path.is_file():
            allpep=pd.read_csv(allpep_path);glyco=pd.read_csv(glyco_path)
            cols=[c for c in glyco if re.fullmatch(r'.+ TMT-1(?:2[6-9]|3[01])',c) and c in allpep]
            if cols:
                numerator=glyco[cols].sum();denominator=allpep[cols].sum();other=np.maximum(denominator-numerator,0);ratio=np.divide(numerator,denominator,out=np.zeros(len(cols)),where=denominator!=0)
                fig,ax=plt.subplots(figsize=(8.6,5.5));xx=np.arange(len(cols))
                ax.bar(xx,numerator,color=COLORS['reference'],width=.65,label='Valid N-glycopeptide evidence',edgecolor='#272727',linewidth=.6)
                ax.bar(xx,other,bottom=numerator,color=COLORS['neutral'],width=.65,label='Other peptide evidence',edgecolor='#272727',linewidth=.6)
                for i,r in enumerate(ratio):ax.text(i,numerator.iloc[i]/2,f'{r:.1%}',ha='center',va='center',color='white',fontsize=10)
                ax.set(xticks=xx,xticklabels=[c.replace(' TMT-','\nTMT ') for c in cols],ylabel='Total reporter intensity',title='Valid N-glycopeptide intensity composition')
                ax.legend(loc='upper center',bbox_to_anchor=(.5,1.20),ncol=1,fontsize=10)
                save(fig,'nglycopeptide_intensity_composition',glyco_path,'Same original populations: valid nonredundant N-glycopeptide numerator and all-peptide QC-evidence denominator. Fractions displayed as percentages; totals unchanged.')
                additional_source(allpep_path)
    if not record['figures']: raise ValueError('No supported result tables available for independent rendering.')
    record['limitations'].append('Rendering uses the listed frozen tables/logs only. Original script TIFFs remain separate; inspect listed sources and notes for population definitions. No added replicate correlations or outlier exclusions.')
    keep = {f['name'] for f in record['figures']}
    previous = dest/'figure_manifest.json'
    if previous.is_file():
        for old in json.loads(previous.read_text(encoding='utf-8')).get('figures',[]):
            name = old['name']
            if name not in keep and re.fullmatch(r'[A-Za-z0-9_.-]+',name):
                for ext in ('png','pdf','tiff'): (dest/f'{name}.{ext}').unlink(missing_ok=True)
                (previews/f'publication_{name}.png').unlink(missing_ok=True)
    temp=dest/'figure_manifest.json.tmp'
    temp.write_text(json.dumps(record,indent=2,ensure_ascii=False),encoding='utf-8')
    temp.replace(previous)
    (run_dir/'archive.zip').unlink(missing_ok=True)
    print(json.dumps(record,ensure_ascii=False))
    return record

if __name__=='__main__': render(sys.argv[1])
