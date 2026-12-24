"""Shared local API for CLI, website and future Skill. No prompts or cwd changes."""
from dataclasses import dataclass, asdict
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import time
import warnings

@dataclass
class PipelineResult:
    branch: str
    output_dir: str
    metadata: str
    artifacts: list
    events: list
    source_sha256: str
    def to_dict(self):return asdict(self)

class PipelineFailure(RuntimeError):
    def __init__(self, branch, stage, error):
        self.branch, self.stage, self.original_type = branch, stage, type(error).__name__
        super().__init__(f'{branch} / {stage}: {error}')

def run(config, inputs, output_dir, event_sink=None, *, branch):
    from backend.contracts import AnalysisConfig, PIPELINES, validate_inputs
    cfg = config if isinstance(config, AnalysisConfig) else AnalysisConfig.model_validate(config)
    paths = {k:str(Path(v).resolve()) for k,v in inputs.items()}
    dest = Path(output_dir).resolve();dest.mkdir(parents=True,exist_ok=True)
    events=[]
    def emit(kind, **data):
        event={'type':kind,'branch':branch,'time':time.time(),**data};events.append(event)
        if event_sink:event_sink(event)
    emit('stage_started',stage='Input validation')
    try:
        validate_inputs(branch,cfg,paths)
        # Fixed local dependency. Reject missing/broken R before the expensive stages.
        from pipelines.native.g2.science import check_limma_runtime
        runtime = check_limma_runtime()
        for pattern in ('*site_groups_significance*.csv', '11_pqe_significance_*.csv'):
            if any((dest/'tables').glob(pattern)):
                raise ValueError('Output already contains an analysis. Choose an empty output directory.')
    except Exception as exc:
        emit('stage_failed',stage='Input validation',error=str(exc),error_type=type(exc).__name__)
        raise PipelineFailure(branch,'Input validation',exc) from exc
    emit('stage_completed',stage='Input validation',**runtime)
    if branch=='P2':from pipelines.native.p2 import STAGES
    elif branch=='G2':from pipelines.native.g2 import STAGES
    else:raise ValueError('Unsupported branch')
    state=SimpleNamespace()
    for title,execute in STAGES:
        emit('stage_started',stage=title);print(title,flush=True)
        try:
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter('always');execute(state,cfg,paths,dest)
            for warning in captured:emit('warning',stage=title,message=str(warning.message)[:1000],category=warning.category.__name__)
        except Exception as exc:
            emit('stage_failed',stage=title,error=str(exc)[:2000],error_type=type(exc).__name__)
            raise PipelineFailure(branch,title,exc) from exc
        emit('stage_completed',stage=title)
    # Capture versions from the analysis worker, independent of later report retries.
    (dest/'metadata'/'limma_runtime.json').write_text(json.dumps(runtime, indent=2), encoding='utf-8')
    artifacts=[{'path':p.relative_to(dest).as_posix(),'size':p.stat().st_size} for p in sorted(dest.rglob('*')) if p.is_file()]
    metadata='metadata/'+('run_metadata.json' if branch=='P2' else 'run_parameters.json')
    emit('pipeline_completed',stage='Complete',artifact_count=len(artifacts))
    result=PipelineResult(branch,str(dest),metadata,artifacts,events,hashlib.sha256(PIPELINES[branch].read_bytes()).hexdigest())
    (dest/'pipeline_result.json').write_text(json.dumps(result.to_dict(),ensure_ascii=False,indent=2),encoding='utf-8')
    return result
