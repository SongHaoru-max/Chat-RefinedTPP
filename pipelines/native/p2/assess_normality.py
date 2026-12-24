"""Stage 4/6 - Treatment-wise mean DeltaRm population normality assessment. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.all_normal, state.normality_df = evaluate_mean_delta_normality(state.analysis_metrics, state.exp_conditions, state.figures_dir, alpha=NORMALITY_ALPHA_DEFAULT)
    state.normality_df.to_csv(os.path.join(state.tables_dir, '09_mean_delta_rm_population_normality_summary.csv'), index=False)
