"""Immutable report snapshots and rollback-safe publication; no scientific file edits."""
import hashlib
import json
from pathlib import Path
import shutil
import time
from backend.fs_paths import io_path

FILES={'summary.json','environment.json','report.html','report.md','report_evidence.json','model_interpretation.md','interpretation_metadata.json'}

def publish(folder,output,job,register=None):
    folder=io_path(folder);output=io_path(output)
    vid=job['id'];version=folder/'report_versions'/vid
    if version.exists():raise RuntimeError('A report version with this job ID already exists.')
    version.mkdir(parents=True)
    rollback=folder/'report_jobs'/vid/'rollback';rollback.mkdir(parents=True,exist_ok=True)
    changed=[];backed=set()
    try:
        # A fact refresh may reuse an existing model interpretation. Record its provenance.
        for name in FILES:
            source=output/name if (output/name).is_file() else folder/name
            if source.is_file():shutil.copyfile(source,version/name)
        for source in (folder/'previews',output/'previews'):
            if source.is_dir():shutil.copytree(source,version/'previews',dirs_exist_ok=True)
        inherited=not (output/'model_interpretation.md').is_file() and (folder/'model_interpretation.md').is_file()
        metadata={'id':vid,'run_id':job['run_id'],'kind':job['kind'],'created':time.time(),
                  'language':job.get('language','en'),'model':None,'inherited_interpretation':inherited,
                  'policy':__import__('backend.policy',fromlist=['policy_metadata']).policy_metadata()}
        interpretation=version/'interpretation_metadata.json'
        if interpretation.is_file():metadata['interpretation']=json.loads(interpretation.read_text(encoding='utf-8'));metadata['model']=metadata['interpretation'].get('model')
        metadata['sha256']={p.relative_to(version).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in version.rglob('*') if p.is_file()}
        (version/'version.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        for source in sorted(output.rglob('*')):
            if not source.is_file():continue
            relative=source.relative_to(output);dest=folder/relative
            dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.is_file():
                old=rollback/relative;old.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(dest,old);backed.add(relative)
            changed.append(relative)
            temp=dest.with_name(dest.name+'.publish');shutil.copyfile(source,temp);temp.replace(dest)
        if register:register(metadata)
        return metadata
    except Exception:
        for relative in reversed(changed):
            dest=folder/relative
            if relative in backed:shutil.copyfile(rollback/relative,dest)
            else:dest.unlink(missing_ok=True)
            dest.with_name(dest.name+'.publish').unlink(missing_ok=True)
        shutil.rmtree(version,ignore_errors=True)
        raise
    finally:shutil.rmtree(rollback,ignore_errors=True)
