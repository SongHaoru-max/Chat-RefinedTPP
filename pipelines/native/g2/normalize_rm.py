"""Stage 2/10 - PQE Rm calculation and replicate-median normalization. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    print('TMT pairing (high/low): rep1=129/126; rep2=130/127; rep3=131/128')
    state.ctrl_channel_cols = state.sample_channel_cols[state.control_sample]
    state.ch126 = state.ctrl_channel_cols[126]
    state.ch127 = state.ctrl_channel_cols[127]
    state.ch128 = state.ctrl_channel_cols[128]
    state.ch129 = state.ctrl_channel_cols[129]
    state.ch130 = state.ctrl_channel_cols[130]
    state.ch131 = state.ctrl_channel_cols[131]
    state.df_control_complete['Rm1'] = state.df_control_complete[state.ch129] / state.df_control_complete[state.ch126]
    state.df_control_complete['Rm2'] = state.df_control_complete[state.ch130] / state.df_control_complete[state.ch127]
    state.df_control_complete['Rm3'] = state.df_control_complete[state.ch131] / state.df_control_complete[state.ch128]
    state.medians, state.rm_reference_median, state.CF = compute_replicate_median_normalization(state.df_control_complete, ['Rm1', 'Rm2', 'Rm3'])
    for state.col in ['Rm1', 'Rm2', 'Rm3']:
        state.df_control_complete[f'{state.col}_normalized'] = state.df_control_complete[state.col] * state.CF[state.col]
    state.cf_df = pd.DataFrame({'Replicate': ['Rm1', 'Rm2', 'Rm3'], 'Raw_Rm_Median': state.medians.values, 'Reference_Rm_Median': [state.rm_reference_median] * 3, 'Correction_Factor': state.CF.values, 'Protein_Quantitative_Unit': ['Protein Quantitative Entity (PQE)'] * 3})
    state.cf_df.to_csv(os.path.join(state.tables_dir, '03_rm_normalization_factors.csv'), index=False)
    export_csv(state.df_control_complete, os.path.join(state.tables_dir, '04_control_pqes_with_rm.csv'), PROTEIN_EXPORT_RENAME)
    print('Rm normalization completed using unique complete control PQEs.')
