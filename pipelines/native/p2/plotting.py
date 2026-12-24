"""Reference QC plotting helpers. Publication restyling lives in backend.figures."""
from .science import *
def plot_quantification_overlap(per_condition_sets, condition_defs, figures_dir):
    names = [c['name'] for c in condition_defs]
    sets = [per_condition_sets[c['key']] for c in condition_defs]
    n = len(names)
    if n < 2:
        return None
    if n <= 3:
        plt.figure(figsize=(6, 6))
        if n == 2:
            venn2(sets, set_labels=names)
        else:
            venn3(sets, set_labels=names)
        plt.title('Quantified Protein Quantitative Entities (PQEs)')
        outfile = os.path.join(figures_dir, '01_pqe_quantification_overlap.tiff')
        plt.savefig(outfile, dpi=300, format='tiff', bbox_inches='tight')
        plt.close()
        return outfile
    if from_contents is None or UpSet is None:
        print('Warning: upsetplot is unavailable; >3-condition overlap plot skipped.')
        return None
    contents = {c['name']: per_condition_sets[c['key']] for c in condition_defs}
    upset_data = from_contents(contents)
    plt.figure(figsize=(8, 6))
    UpSet(upset_data, show_counts=True).plot()
    outfile = os.path.join(figures_dir, '01_pqe_quantification_overlap_upset.tiff')
    plt.savefig(outfile, dpi=300, format='tiff', bbox_inches='tight')
    plt.close()
    return outfile

def plot_cv_distributions(metrics_df, condition_defs, figures_dir, cv_cutoff):
    files = []
    for cond in condition_defs:
        key = cond['key']
        col = f'raw_rm_cv__{key}'
        values = metrics_df[col].replace([np.inf, -np.inf], np.nan).dropna().sort_values(ascending=False).reset_index(drop=True)
        if values.empty:
            continue
        rank = np.arange(1, len(values) + 1)
        prop30 = float((values <= 0.3).mean() * 100.0)
        prop40 = float((values <= 0.4).mean() * 100.0)
        propcut = float((values <= cv_cutoff).mean() * 100.0)
        plt.figure(figsize=(6, 4))
        plt.scatter(rank, values.values, s=20, alpha=0.72)
        plt.axhline(cv_cutoff, linestyle='--', linewidth=1)
        plt.xlabel('PQEs sorted by raw-Rm CV (high to low)')
        plt.ylabel('BioRep CV of raw Rm')
        plt.title(f"Raw-Rm CV distribution - {cond['name']}")
        ytop = max(float(values.max()) * 1.05, cv_cutoff + 0.08, 0.5)
        plt.ylim(0, ytop)
        plt.text(0.61 * len(values), min(0.305, ytop * 0.92), f'<=30%: {prop30:.1f}%', fontsize=9)
        plt.text(0.61 * len(values), min(0.405, ytop * 0.92), f'<=40%: {prop40:.1f}%', fontsize=9)
        if not np.isclose(cv_cutoff, 0.3) and (not np.isclose(cv_cutoff, 0.4)):
            plt.text(0.61 * len(values), min(cv_cutoff + 0.01, ytop * 0.92), f'<={cv_cutoff * 100:.0f}%: {propcut:.1f}%', fontsize=9)
        plt.tight_layout()
        outfile = os.path.join(figures_dir, f'02_raw_rm_cv_distribution_{key}.tiff')
        plt.savefig(outfile, dpi=300, format='tiff')
        plt.close()
        files.append(outfile)
    return files

def plot_mean_delta_normality(series, cond, figures_dir):
    arr = pd.Series(series).replace([np.inf, -np.inf], np.nan).dropna().astype(float)
    if arr.empty:
        return []
    key = cond['key']
    files = []
    plt.figure(figsize=(6, 4))
    plt.hist(arr.values, bins=30, density=True, alpha=0.72)
    try:
        arr.plot(kind='kde', linewidth=1.5)
    except Exception:
        pass
    plt.xlabel('Mean DeltaRm across biological replicates')
    plt.ylabel('Density')
    plt.title(f"Mean DeltaRm distribution - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f'03_mean_delta_rm_hist_kde_{key}.tiff')
    plt.savefig(outfile, dpi=300, format='tiff')
    plt.close()
    files.append(outfile)
    plt.figure(figsize=(6, 4))
    sm.qqplot(arr.values, line='s', ax=plt.gca())
    plt.title(f"Mean DeltaRm Q-Q plot - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f'04_mean_delta_rm_qqplot_{key}.tiff')
    plt.savefig(outfile, dpi=300, format='tiff')
    plt.close()
    files.append(outfile)
    plt.figure(figsize=(6, 4))
    sm.ProbPlot(arr.values).ppplot(line='45', ax=plt.gca())
    plt.title(f"Mean DeltaRm P-P plot - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f'05_mean_delta_rm_ppplot_{key}.tiff')
    plt.savefig(outfile, dpi=300, format='tiff')
    plt.close()
    files.append(outfile)
    return files

def plot_volcano(result_df, cond, figures_dir, significance_label, delta_threshold):
    plot_df = result_df[['mean_delta_rm', 'significance_value', 'significant']].copy()
    plot_df = plot_df.replace([np.inf, -np.inf], np.nan).dropna()
    if plot_df.empty:
        return None
    plot_df['neglog10stat'] = -np.log10(np.clip(plot_df['significance_value'].values, 1e-300, None))
    up = plot_df['significant'] & (plot_df['mean_delta_rm'] > 0)
    down = plot_df['significant'] & (plot_df['mean_delta_rm'] < 0)
    other = ~(up | down)
    plt.figure(figsize=(6.2, 5))
    plt.scatter(plot_df.loc[other, 'mean_delta_rm'], plot_df.loc[other, 'neglog10stat'], s=14, alpha=0.6, label='Other')
    plt.scatter(plot_df.loc[up, 'mean_delta_rm'], plot_df.loc[up, 'neglog10stat'], s=18, alpha=0.85, label='Up significant')
    plt.scatter(plot_df.loc[down, 'mean_delta_rm'], plot_df.loc[down, 'neglog10stat'], s=18, alpha=0.85, label='Down significant')
    plt.axvline(delta_threshold, linestyle='--', linewidth=1)
    plt.axvline(-delta_threshold, linestyle='--', linewidth=1)
    plt.axhline(-np.log10(0.05), linestyle='--', linewidth=1)
    plt.xlabel('Mean DeltaRm across biological replicates')
    plt.ylabel(f'-log10({significance_label})')
    plt.title(f"PQE differential volcano - {cond['name']}")
    plt.legend(frameon=False, fontsize=8)
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f"06_pqe_volcano_{cond['key']}.tiff")
    plt.savefig(outfile, dpi=300, format='tiff')
    plt.close()
    return outfile
