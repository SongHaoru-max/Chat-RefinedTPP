"""Persistent local report queue. One killable child at a time; no web request runs a model.
A cancelled, timed-out or interrupted child never publishes its staged files.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
import tempfile
from backend.process_control import attach_child

BUSY=('queued','running')

class ReportQueue:
    def __init__(self,data,root,lock,stop,model_slots):
        self.data,self.root,self.lock,self.stop,self.model_slots=Path(data),Path(root),lock,stop,model_slots
        self.wake=threading.Event();self.processes={}

    def db(self):
        import sqlite3
        db=sqlite3.connect(self.data/'platform.sqlite3',timeout=15);db.row_factory=sqlite3.Row
        return db

    def query(self,sql,args=(),one=False):
        with self.db() as db:rows=db.execute(sql,args).fetchall()
        return (dict(rows[0]) if rows else None) if one else [dict(x) for x in rows]

    def write(self,sql,args=()):
        with self.db() as db:db.execute(sql,args)

    def initialize(self):
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS report_preferences(task_id TEXT PRIMARY KEY REFERENCES tasks(id),auto_model INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS report_jobs(id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),user_id TEXT NOT NULL REFERENCES users(id),kind TEXT NOT NULL,status TEXT NOT NULL,created REAL NOT NULL,started REAL,finished REAL,error TEXT,model TEXT,refresh INTEGER NOT NULL DEFAULT 0);
            CREATE UNIQUE INDEX IF NOT EXISTS active_report_kind ON report_jobs(run_id,kind) WHERE status IN ('queued','running');
            CREATE INDEX IF NOT EXISTS report_queue_order ON report_jobs(status,created);
            ''')
            for table in ('report_jobs','report_preferences'):
                if 'language' not in {r[1] for r in db.execute('PRAGMA table_info('+table+')')}:
                    db.execute("ALTER TABLE "+table+" ADD COLUMN language TEXT NOT NULL DEFAULT 'en'")
            db.execute("UPDATE report_jobs SET status='interrupted',finished=?,error='Service stopped during report generation. Retry explicitly; analysis and previous report are retained.' WHERE status='running'",(time.time(),))
            db.execute("UPDATE runs SET report_status='interrupted' WHERE id IN (SELECT run_id FROM report_jobs WHERE kind='facts' AND status='interrupted') AND report_status='running'")

    def latest(self,rid):
        return {kind:self.query('SELECT * FROM report_jobs WHERE run_id=? AND kind=? ORDER BY created DESC LIMIT 1',(rid,kind),one=True) for kind in ('facts','interpretation')}

    def preferences(self,tid):
        row=self.query('SELECT auto_model,language FROM report_preferences WHERE task_id=?',(tid,),one=True)
        return {'auto_model':bool(row and row['auto_model']),'language':row['language'] if row else 'en'}

    def enqueue(self,rid,kind,user_id,refresh=False,language=None):
        if kind not in ('facts','interpretation'):raise ValueError('Unknown report kind')
        with self.lock:
            if language is None:
                manifest=self.data/'runs'/rid/'manifest.json'
                language=json.loads(manifest.read_text(encoding='utf-8')).get('report_language','en') if manifest.is_file() else 'en'
            if kind=='facts':language='en'
            if language not in ('en','zh'):raise ValueError('Report language must be en or zh.')
            active=self.query("SELECT * FROM report_jobs WHERE run_id=? AND kind=? AND status IN ('queued','running')",(rid,kind),one=True)
            if active:
                if kind=='interpretation' and active['language']!=language:raise ValueError('A report in another language is active; wait or cancel it first.')
                if refresh and kind=='facts' and active['status']=='running':self.write('UPDATE report_jobs SET refresh=1 WHERE id=?',(active['id'],))
                return active
            # Figure completion must never revive an explicitly cancelled or
            # unsuccessful job. Only a manual retry may create its successor.
            if refresh and kind=='facts':
                prior=self.latest(rid)['facts']
                if prior and prior['status']!='succeeded':
                    return prior
            if kind=='interpretation':
                if len(self.query("SELECT id FROM report_jobs WHERE kind='interpretation' AND status IN ('queued','running')"))>=10:raise ValueError('Model report queue is full (10).')
                if len(self.query("SELECT id FROM report_jobs WHERE kind='interpretation' AND user_id=? AND status IN ('queued','running')",(user_id,)))>=2:raise ValueError('At most two queued/running model reports per account.')
            job={'id':uuid.uuid4().hex,'run_id':rid,'user_id':user_id,'kind':kind,'status':'queued','created':time.time(),'language':language}
            self.write('INSERT INTO report_jobs(id,run_id,user_id,kind,status,created,language) VALUES(?,?,?,?,?,?,?)',tuple(job[x] for x in ('id','run_id','user_id','kind','status','created','language')))
            if kind=='facts':self.write("UPDATE runs SET report_status='queued' WHERE id=?",(rid,))
            self.wake.set();return job

    def record_failure(self,rid,kind,uid,error):
        jid=uuid.uuid4().hex
        self.write("INSERT INTO report_jobs(id,run_id,user_id,kind,status,created,finished,error) VALUES(?,?,?,?,'failed',?,?,?)",(jid,rid,uid,kind,time.time(),time.time(),error))

    def cancel(self,job_id):
        with self.lock:
            job=self.query('SELECT * FROM report_jobs WHERE id=?',(job_id,),one=True)
            if not job or job['status'] not in BUSY:return job
            self.write("UPDATE report_jobs SET status='cancelled',finished=?,error='Cancelled by user; analysis and previous report retained.' WHERE id=?",(time.time(),job_id))
            proc=self.processes.get(job_id)
            if proc and proc.poll() is None:proc.kill()
            if job['kind']=='facts':self.write("UPDATE runs SET report_status='cancelled' WHERE id=?",(job['run_id'],))
            return self.query('SELECT * FROM report_jobs WHERE id=?',(job_id,),one=True)

    def dependency(self,job):
        figures=self.query('SELECT status FROM figure_jobs WHERE run_id=?',(job['run_id'],),one=True)
        if figures and figures['status'] in BUSY:return 'figures'
        if job['kind']=='facts':return None
        facts=self.query("SELECT * FROM report_jobs WHERE run_id=? AND kind='facts' ORDER BY created DESC LIMIT 1",(job['run_id'],),one=True)
        if facts and facts['status'] in BUSY:return 'factual report'
        return None

    def run(self):
        while not self.stop.is_set():
            selected=None;slot=False
            with self.lock:
                for job in self.query("SELECT * FROM report_jobs WHERE status='queued' ORDER BY CASE kind WHEN 'facts' THEN 0 ELSE 1 END,created"):
                    if self.dependency(job):continue
                    if job['kind']=='interpretation':
                        if not self.model_slots.acquire(blocking=False):continue
                        slot=True
                    selected=job;self.write("UPDATE report_jobs SET status='running',started=?,error=NULL WHERE id=?",(time.time(),job['id']))
                    if job['kind']=='facts':self.write("UPDATE runs SET report_status='running' WHERE id=?",(job['run_id'],))
                    break
            if selected:
                try:self.execute(selected)
                finally:
                    if slot:self.model_slots.release()
            else:
                self.wake.wait(.3);self.wake.clear()

    def command(self,folder,kind,jid):
        return [sys.executable,str(self.root/'backend/child_entry.py'),'module','backend.report_worker',str(folder),kind,jid]

    def execute(self,job):
        rid,jid,kind=job['run_id'],job['id'],job['kind'];folder=self.data/'runs'/rid
        staging=__import__('backend.fs_paths',fromlist=['io_path']).io_path(folder/'report_jobs'/jid)
        status='failed';error=None
        short_output=None
        try:
            staging.mkdir(parents=True,exist_ok=True)
            timeout=max(1,int(os.environ.get('REFINEDTPP_MODEL_REPORT_TIMEOUT' if kind=='interpretation' else 'REFINEDTPP_FACT_REPORT_TIMEOUT','300' if kind=='interpretation' else '120')))
            short_output=Path(tempfile.mkdtemp(prefix='rtp-report-'))/'output'
            with (staging/'worker.log').open('w',encoding='utf-8') as log:
                with self.lock:
                    if self.query('SELECT status FROM report_jobs WHERE id=?',(jid,),one=True)['status']!='running':return
                    proc=subprocess.Popen(self.command(folder,kind,jid),cwd=self.root,
                        env=dict(os.environ,MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',REFINEDTPP_REPORT_LANGUAGE=job.get('language','en'),REFINEDTPP_REPORT_OUTPUT=str(short_output),REFINEDTPP_PARENT_PID=str(os.getpid())),stdout=log,stderr=subprocess.STDOUT)
                    attach_child(proc)
                    self.processes[jid]=proc
                start=time.monotonic()
                while proc.poll() is None:
                    if self.stop.wait(.1):status='interrupted';proc.kill();break
                    if time.monotonic()-start>timeout:status='timed_out';proc.kill();break
                code=proc.wait()
                if self.stop.is_set():status='interrupted'
            if status in ('interrupted','timed_out'):error=f'Report {status}; analysis and previous report retained. Retry explicitly.'
            elif code!=0:
                failure=staging/'error.json'
                error=json.loads(failure.read_text(encoding='utf-8')).get('error','Report worker failed.') if failure.is_file() else 'Report worker failed. Inspect its log; analysis is retained.'
            else:status='succeeded'
            with self.lock:
                current=self.query('SELECT * FROM report_jobs WHERE id=?',(jid,),one=True)
                if current['status']=='cancelled':return
                if status=='succeeded':
                    output=short_output if short_output.is_dir() else staging/'output'
                    # Validate the entire staged set before replacing any existing report.
                    allowed={'summary.json','environment.json','report.html','report.md','report_evidence.json','model_interpretation.md','interpretation_metadata.json'}
                    generated=[p for p in sorted(output.rglob('*')) if p.is_file()]
                    required={'summary.json','report.html','report.md','report_evidence.json'}
                    if kind=='interpretation':required|={'model_interpretation.md','interpretation_metadata.json'}
                    if not required<={p.relative_to(output).as_posix() for p in generated}:raise RuntimeError('Report worker produced an incomplete output set')
                    for path in generated:
                        rel=path.relative_to(output)
                        if rel.as_posix() not in allowed and not (rel.parent.as_posix()=='previews' and path.suffix=='.png'):raise RuntimeError('Unexpected staged report file')
                    from backend.report_versions import publish
                    def register(metadata):
                        self.write('INSERT INTO report_versions(id,run_id,kind,created,metadata) VALUES(?,?,?,?,?)',(jid,rid,kind,metadata['created'],json.dumps(metadata,ensure_ascii=False)))
                    metadata=publish(folder,output,job,register)
                    (folder/'archive.zip').unlink(missing_ok=True)
                    # Staged data is removed in finally after immutable snapshot publication.
                model=os.environ.get('OPENAI_MODEL') if kind=='interpretation' else None
                self.write('UPDATE report_jobs SET status=?,finished=?,error=?,model=? WHERE id=?',(status,time.time(),error,model,jid))
                if kind=='facts':
                    self.write('UPDATE runs SET report_status=?,status=?,error=? WHERE id=?',(status,'succeeded' if status=='succeeded' else 'report_failed',None if status=='succeeded' else error,rid))
                    if current['refresh'] and status=='succeeded':
                        self.enqueue(rid,'facts',job['user_id'])
                self.wake.set()
        except Exception as exc:
            with self.lock:
                current=self.query('SELECT status FROM report_jobs WHERE id=?',(jid,),one=True)
                if current and current['status']!='cancelled':
                    self.write("UPDATE report_jobs SET status='failed',finished=?,error=? WHERE id=?",(time.time(),str(exc)[:300],jid))
                    if kind=='facts':self.write("UPDATE runs SET report_status='failed',status='report_failed',error=? WHERE id=?",(str(exc)[:300],rid))
        finally:
            shutil.rmtree(staging/'output',ignore_errors=True)
            if short_output is not None:shutil.rmtree(short_output.parent,ignore_errors=True)
            # Only signal that the worker is gone after both staging areas are clean.
            with self.lock:self.processes.pop(jid,None)
