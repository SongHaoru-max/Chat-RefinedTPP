"""Versioned runtime instructions and lightweight tool boundaries, not a prose censor."""
import hashlib
import json
from pathlib import Path

POLICY_PATH = Path(__file__).with_name('prompts') / 'agent_policy.md'

def policy_text():
    return POLICY_PATH.read_text(encoding='utf-8')

def policy_metadata():
    data=POLICY_PATH.read_bytes()
    return {'version':'1.0.0','sha256':hashlib.sha256(data).hexdigest()}

TOOL_FIELDS = {
    'search_pubmed':{'gene','site'},
    'get_analysis_context':set(), 'validate_current_inputs':set(), 'request_analysis_run':set(),
    'get_experiment_design':set(), 'read_run_evidence':set(), 'request_figure_redraw':set(),
    'propose_configuration':{'patch_json','reason'}, 'propose_experiment_design':{'patch_json','reason'},
    'read_result_table':{'path','query'}, 'summarize_result_table':{'path','query'},
    'request_report_generation':{'kind'},
}

def validate_tool(name, arguments):
    if name not in TOOL_FIELDS or not isinstance(arguments,dict):
        raise ValueError('Tool or arguments not allowed.')
    required=TOOL_FIELDS[name]-({'reason'} if name=='propose_configuration' else set())
    if not required<=set(arguments) or not set(arguments)<=TOOL_FIELDS[name]:
        raise ValueError('Unexpected or missing tool arguments.')
    for key,value in arguments.items():
        if not isinstance(value,str) or len(value)> (16000 if key=='patch_json' else 2000):
            raise ValueError('Invalid tool argument type or length.')
    if 'path' in arguments:
        path=arguments['path'].replace('\\','/')
        if path.startswith(('/','~')) or ':' in path or '..' in path.split('/'):
            raise ValueError('Choose a relative result path in the selected run.')
    if name=='request_report_generation' and arguments['kind'] not in ('facts','interpretation'):
        raise ValueError('Unknown report kind.')
    return arguments
