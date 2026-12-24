"""Subprocess-only report generation. Output is staged; the queue publishes after success."""
import json
import os
from pathlib import Path
import re
import sys
import time
from backend.reports import build_report
from backend.fs_paths import io_path
from backend import assistant


def main(folder,kind,jid):
    folder=io_path(folder);staging=folder/'report_jobs'/jid;output=io_path(os.environ.get('REFINEDTPP_REPORT_OUTPUT',staging/'output'));output.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if kind=='interpretation':
        if not assistant.available():raise RuntimeError('Model is not configured. Factual report and analysis are available; configure the provider then retry.')
        evidence_path=folder/'report_evidence.json'
        if not evidence_path.is_file():raise RuntimeError('Factual report evidence is unavailable. Retry the factual report first.')
        evidence=json.loads(evidence_path.read_text(encoding='utf-8'))
        context={'selected_run':{'id':manifest['run_id']},'report_evidence':evidence,
                 'instruction':'Use only supplied evidence. Cite existing IDs such as [E1]. Do not invent sources or numerical results. Separate findings from hypotheses. No causal claims. State missing evidence.'}
        language=os.environ.get('REFINEDTPP_REPORT_LANGUAGE','en')
        prompt=('Write this report in Chinese.' if language=='zh' else 'Write this report in English.')+' Explain the experimental design, QC, recorded statistical route, differential results and limitations. Cite supplied evidence IDs such as [E1]. Use Markdown headings, lists and tables. Do not translate identifiers or invent sources.'
        context['report_language']=language
        answer,_=assistant.respond([],prompt,context)
        if language=='en' and len(re.findall(r'[\u4e00-\u9fff]',answer))>40 and len(re.findall(r'[\u4e00-\u9fff]',answer))>len(re.findall(r'[A-Za-z]',answer))*.4:
            raise RuntimeError('The model returned predominantly Chinese for an English report. Previous reports are retained; retry or choose Chinese explicitly.')
        valid={s['id'] for s in evidence['sources']};cited=set(re.findall(r'\[(E\d+)\]',answer))
        if not cited or not cited<=valid:raise RuntimeError('Model interpretation has missing or unknown evidence citations. Factual report retained; retry interpretation.')
        metadata={'job_id':jid,'run_id':manifest['run_id'],'generated':time.time(),'model':os.environ['OPENAI_MODEL'],
                  'language':language,'protocol':assistant.protocol(),'citations':sorted(cited),'citation_check':'Source identifiers exist; interpretation correctness still requires review.'}
        (output/'model_interpretation.md').write_text('Run '+manifest['run_id']+' · Model '+os.environ['OPENAI_MODEL']+'\n\n'+answer,encoding='utf-8')
        (output/'interpretation_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    build_report(folder,manifest,destination=output)

if __name__=='__main__':
    try:main(*sys.argv[1:])
    except Exception as exc:
        staging=io_path(Path(sys.argv[1])/'report_jobs'/sys.argv[3])
        message=str(exc)[:600];key=os.environ.get('OPENAI_API_KEY','')
        if key:message=message.replace(key,'[REDACTED]')
        message=re.sub(r'sk-[A-Za-z0-9_-]+','[REDACTED]',message)
        (staging/'error.json').write_text(json.dumps({'error':message}),encoding='utf-8')
        raise SystemExit(1)
