"""Local-first alpha: real accounts, durable tasks, bounded subprocess execution."""
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import uuid
import zipfile

from backend.settings import load_local_settings, configuration_status
load_local_settings()
os.environ.setdefault('MPLBACKEND', 'Agg')
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.contracts import AnalysisConfig, PIPELINES, ROOT, branch_config, inspect_csv, validate_inputs
from backend.reports import build_report
from backend import assistant, agent, site_api, pubmed_mcp
from backend.report_jobs import ReportQueue
from backend.input_contracts import file_requirements
from backend.version import VERSION
from backend import memory, migrations
from backend.policy import policy_metadata, validate_tool
from backend.process_control import attach_child
from backend.evidence import table_facts
from backend.preflight import design_report
from backend.instance import installation_lock

DATA = Path(os.environ.get('REFINEDTPP_DATA_DIR', ROOT / 'data')).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'platform.sqlite3'
LOCK = threading.RLock()
WAKE = threading.Event()
STOP = threading.Event()
PROCESSES = {}
REPLOTS = {}
CHAT_TASKS = set()
# Transient, task-scoped status only. Never persist prompts, tokens or a stale
# "running" indicator after restart.
ACTIVE_TURNS = {}
LIMIT = 100 * 1024 * 1024
ACTIVE = ('queued', 'running', 'cancelling')
MAX_SECONDS = int(os.environ.get('REFINEDTPP_RUN_TIMEOUT', '1800'))
LOGIN_ATTEMPTS = {}
REPORTS=ReportQueue(DATA,ROOT,LOCK,STOP,assistant.MODEL_SLOTS)


def now():
    return time.time()


def connect():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def query(sql, args=(), one=False):
    with connect() as db:
        values = db.execute(sql, args).fetchall()
    return (dict(values[0]) if values else None) if one else [dict(v) for v in values]


def write(sql, args=()):
    with connect() as db:
        db.execute(sql, args)


def initialize():
    old_version=migrations.check_version(DB)
    backup=migrations.backup_database(DB) if DB.exists() and old_version<migrations.SCHEMA_VERSION else None
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),name TEXT NOT NULL,branch TEXT NOT NULL,
        config TEXT NOT NULL,files TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL,deleted INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,task_id TEXT NOT NULL REFERENCES tasks(id),user_id TEXT NOT NULL REFERENCES users(id),
        status TEXT NOT NULL,created REAL NOT NULL,finished REAL,error TEXT,stage TEXT NOT NULL DEFAULT '',analysis_status TEXT NOT NULL DEFAULT 'pending',
        report_status TEXT NOT NULL DEFAULT 'pending');
        CREATE TABLE IF NOT EXISTS workbench_turns(task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,scope TEXT,last_turn TEXT,PRIMARY KEY(task_id,scope));
        CREATE TABLE IF NOT EXISTS workbench_sources(run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,content TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS workbench_notes(run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,revision INTEGER NOT NULL,content TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES tasks(id),role TEXT NOT NULL,content TEXT NOT NULL,created REAL NOT NULL);
        ''')
        db.executescript("""
        CREATE TABLE IF NOT EXISTS experiment_states(scope TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), design TEXT NOT NULL, trace TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'collecting',updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS run_reviews(token TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id), user_id TEXT NOT NULL REFERENCES users(id), fingerprint TEXT NOT NULL, created REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS provider_turns(id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES tasks(id),provider_key TEXT NOT NULL,messages TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS figure_jobs(run_id TEXT PRIMARY KEY REFERENCES runs(id),status TEXT NOT NULL,error TEXT,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS intake_archives(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),task_id TEXT REFERENCES tasks(id),created REAL NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS intake_turns(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT NOT NULL REFERENCES users(id),provider_key TEXT NOT NULL,messages TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS intake_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT NOT NULL REFERENCES users(id),role TEXT NOT NULL,content TEXT NOT NULL,created REAL NOT NULL);
        """)
        db.execute("UPDATE figure_jobs SET status='interrupted',error='Server stopped during rendering. Select Redraw figures to retry.' WHERE status IN ('queued','running')")
        db.execute("UPDATE runs SET status='interrupted',analysis_status='interrupted',report_status='skipped',error='Server restarted; create a new run to retry.',finished=? WHERE status IN ('running','queued','cancelling')", (now(),))
        db.execute('DELETE FROM run_reviews WHERE created < ?', (now()-600,))
        db.execute('DELETE FROM sessions WHERE expires < ?', (now(),))
    REPORTS.initialize()
    migrations.migrate(DB,backup)


def run_path(run_id):
    return DATA / 'runs' / run_id


def file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def worker():
    while not STOP.is_set():
        with LOCK:
            item = query("SELECT * FROM runs WHERE status='queued' ORDER BY created LIMIT 1", one=True)
            if item:
                write("UPDATE runs SET status='running',analysis_status='running',stage='Preparing isolated process' WHERE id=?", (item['id'],))
        if not item:
            WAKE.wait(0.5)
            WAKE.clear()
            continue
        rid = item['id']
        folder = run_path(rid)
        error = None
        cancelled = False
        code = -1
        try:
            with (folder / 'execution.log').open('w', encoding='utf-8') as logfile:
                with LOCK:
                    state = query('SELECT status FROM runs WHERE id=?', (rid,), one=True)['status']
                    if state == 'cancelling':
                        cancelled = True
                        proc = None
                    else:
                        env = os.environ.copy()
                        # The local numerical worker and R process do not need provider credentials.
                        env.pop('OPENAI_API_KEY', None)
                        env.update(MPLBACKEND='Agg', PYTHONUNBUFFERED='1', OMP_NUM_THREADS='1',
                                   OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', REFINEDTPP_PARENT_PID=str(os.getpid()))
                        proc = subprocess.Popen([sys.executable, '-u', str(ROOT/'backend/child_entry.py'), 'script', str(ROOT / 'backend' / 'runner.py'), str(folder / 'manifest.json')],
                            stdout=logfile, stderr=subprocess.STDOUT, cwd=folder, env=env)
                        attach_child(proc)
                        PROCESSES[rid] = proc
                start = now()
                while proc is not None and proc.poll() is None:
                    state = query('SELECT status FROM runs WHERE id=?', (rid,), one=True)['status']
                    if state == 'cancelling' or STOP.is_set():
                        cancelled = True
                        proc.kill()
                    elif now() - start > MAX_SECONDS:
                        error = f'Run exceeded the {MAX_SECONDS}-second local execution limit.'
                        proc.kill()
                    time.sleep(0.2)
                if proc is not None:
                    code = proc.wait()
            # Synchronize cancellation with finalization so an acknowledged cancel cannot become success.
            with LOCK:
                if query('SELECT status FROM runs WHERE id=?', (rid,), one=True)['status'] == 'cancelling':
                    cancelled = True
                if cancelled:
                    write("UPDATE runs SET status='cancelled',analysis_status='cancelled',report_status='skipped',finished=? WHERE id=?", (now(), rid))
                elif code != 0:
                    log = (folder / 'execution.log').read_text(encoding='utf-8', errors='replace')
                    lines = [x.strip() for x in log.splitlines() if x.strip()]
                    error = error or (lines[-1][:1000] if lines else f'Pipeline exited with code {code}')
                    write("UPDATE runs SET status='failed',analysis_status='failed',report_status='skipped',error=?,finished=? WHERE id=?", (error, now(), rid))
                else:
                    write("UPDATE runs SET analysis_status='succeeded',stage='Building evidence report' WHERE id=?", (rid,))
                    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
                    write("UPDATE runs SET status='succeeded',report_status='queued',stage='Analysis complete; reports and figures queued',finished=? WHERE id=?",(now(),rid))
                    REPORTS.enqueue(rid,'facts',item['user_id'])
                    enqueue_figures(rid)
                    if manifest.get('auto_model_report'):
                        try:REPORTS.enqueue(rid,'interpretation',item['user_id'])
                        except ValueError as exc:REPORTS.record_failure(rid,'interpretation',item['user_id'],str(exc))

        except Exception as exc:
            write("UPDATE runs SET status='failed',analysis_status='failed',error=?,finished=? WHERE id=?", (str(exc)[:1000], now(), rid))
        finally:
            with LOCK:
                PROCESSES.pop(rid, None)


def enqueue_figures(rid):
    with LOCK:
        if any(j and j['status']=='running' for j in REPORTS.latest(rid).values()):
            raise HTTPException(409,'Wait for the current report before redrawing figures.')
        job=query('SELECT status FROM figure_jobs WHERE run_id=?',(rid,),one=True)
        if job and job['status'] in ('queued','running'): return job['status']
        write("INSERT INTO figure_jobs(run_id,status,created) VALUES(?,'queued',?) ON CONFLICT(run_id) DO UPDATE SET status='queued',error=NULL,created=excluded.created",(rid,now()))
        (run_path(rid)/'archive.zip').unlink(missing_ok=True)
    return 'queued'


def figure_worker():
    # Independent single process queue: rendering never holds the API database lock.
    while not STOP.is_set():
        with LOCK:
            job=query("SELECT run_id FROM figure_jobs WHERE status='queued' ORDER BY created LIMIT 1",one=True)
            if job: write("UPDATE figure_jobs SET status='running' WHERE run_id=?",(job['run_id'],))
        if not job:
            STOP.wait(.3);continue
        rid=job['run_id'];folder=run_path(rid)
        try:
            with (folder/'replot.log').open('w',encoding='utf-8') as log:
                with LOCK:
                    proc=subprocess.Popen([sys.executable,str(ROOT/'backend/child_entry.py'),'module','backend.figures',str(folder)],cwd=ROOT,
                        env=dict(os.environ,MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',REFINEDTPP_PARENT_PID=str(os.getpid())),stdout=log,stderr=subprocess.STDOUT)
                    attach_child(proc)
                    REPLOTS[rid]=proc
                start=now()
                while proc.poll() is None:
                    if STOP.wait(.2) or now()-start>MAX_SECONDS: proc.kill()
                code=proc.wait()
            status='interrupted' if STOP.is_set() else 'succeeded' if code==0 else 'failed'
            error=None if status=='succeeded' else 'Figure rendering did not finish. Analysis tables are retained; inspect replot.log and retry.'
            with LOCK:
                (folder/'archive.zip').unlink(missing_ok=True)
                write('UPDATE figure_jobs SET status=?,error=? WHERE run_id=?',(status,error,rid))
                if status=='succeeded':
                    owner=query('SELECT user_id FROM runs WHERE id=?',(rid,),one=True)
                    REPORTS.enqueue(rid,'facts',owner['user_id'],refresh=True)
        except Exception as exc:
            write("UPDATE figure_jobs SET status='failed',error=? WHERE run_id=?",(str(exc)[:300],rid))
        finally:
            with LOCK: REPLOTS.pop(rid,None)


@asynccontextmanager
async def lifespan(_app):
    with installation_lock(DATA):
        initialize()
        STOP.clear()
        thread = threading.Thread(target=worker, name='analysis-worker', daemon=True)
        thread.start()
        figures_thread=threading.Thread(target=figure_worker,name='figure-worker',daemon=True)
        figures_thread.start()
        reports_thread=threading.Thread(target=REPORTS.run,name='report-worker',daemon=True)
        reports_thread.start()
        try:
            yield
        finally:
            STOP.set()
            WAKE.set()
            with LOCK:
                for proc in list(PROCESSES.values())+list(REPLOTS.values())+list(REPORTS.processes.values()):
                    if proc.poll() is None:
                        proc.kill()
            thread.join(timeout=8)
            figures_thread.join(timeout=8)
            REPORTS.wake.set()
            reports_thread.join(timeout=8)


app = FastAPI(title='Chat-RefinedTPP local workspace', version=VERSION, lifespan=lifespan)
hosts = ['localhost', '127.0.0.1', '[::1]', 'testserver']
if os.environ.get('REFINEDTPP_PREVIEW') == '1':
    hosts.append('terminal.local')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)


@app.middleware('http')
async def same_origin(request: Request, call_next):
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        origin = request.headers.get('origin')
        if (origin and urlsplit(origin).netloc != request.headers.get('host')) or request.headers.get('x-requested-with') != 'RefinedTPP':
            return JSONResponse({'detail': 'Same-origin request header required.'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['X-Frame-Options'] = 'DENY'
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


def current_user(request: Request):
    token = request.cookies.get('rt_session', '')
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    row = query('SELECT users.id,users.email FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>?', (token_hash, now()), one=True)
    if not row:
        raise HTTPException(401, 'Sign in to continue.')
    return row


def own_task(tid, user, allow_deleted=False):
    row = query('SELECT * FROM tasks WHERE id=? AND user_id=?', (tid, user['id']), one=True)
    if not row or (row['deleted'] and not allow_deleted):
        raise HTTPException(404, 'Task not found.')
    return row


def own_run(rid, user):
    row = query('SELECT * FROM runs WHERE id=? AND user_id=?', (rid, user['id']), one=True)
    if not row:
        raise HTTPException(404, 'Run not found.')
    own_task(row['task_id'], user)
    return row


from backend import workbench
workbench.install(app, current_user, own_run, connect)
site_api.install(app, current_user, own_run, own_task, run_path)
from backend import draft_assist
draft_assist.install(app, current_user, own_run, own_task, connect, run_path)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    return f'{salt}:{digest}'


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=256)


def session_cookie(response, uid):
    token = secrets.token_urlsafe(32)
    write('INSERT INTO sessions VALUES(?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), uid, now() + 7*86400))
    response.set_cookie('rt_session', token, httponly=True, samesite='strict', max_age=7*86400,
                        secure=os.environ.get('REFINEDTPP_SECURE_COOKIE') == '1')


@app.post('/api/auth/{action}')
def authenticate(action: str, body: Credentials, request: Request, response: Response):
    if action not in ('signup', 'signin'):
        raise HTTPException(404)
    email = body.email.strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise HTTPException(422, 'Enter a valid email address.')
    key = request.client.host if request.client else 'local'
    with LOCK:
        attempts = [x for x in LOGIN_ATTEMPTS.get(key, []) if x > now()-300]
        if len(attempts) >= 20:
            raise HTTPException(429, 'Too many authentication attempts; wait five minutes.')
        attempts.append(now())
        LOGIN_ATTEMPTS[key] = attempts
        row = query('SELECT * FROM users WHERE email=?', (email,), one=True)
        if action == 'signup':
            if row:
                raise HTTPException(409, 'Account already exists; sign in instead.')
            uid = uuid.uuid4().hex
            write('INSERT INTO users VALUES(?,?,?)', (uid, email, password_hash(body.password)))
        else:
            candidate = password_hash(body.password, row['password'].split(':')[0]) if row else password_hash(body.password)
            if not row or not hmac.compare_digest(candidate, row['password']):
                raise HTTPException(401, 'Email or password is incorrect.')
            uid = row['id']
        old = request.cookies.get('rt_session')
        if old:
            write('DELETE FROM sessions WHERE token=?', (hashlib.sha256(old.encode()).hexdigest(),))
        session_cookie(response, uid)
    return {'id': uid, 'email': email, 'assistant_mode': 'model' if assistant.available() else 'rules'}


@app.get('/api/me')
def me(user=Depends(current_user)):
    return {**user, 'assistant_mode': 'model' if assistant.available() else 'rules'}


@app.post('/api/logout')
def logout(request: Request, response: Response, user=Depends(current_user)):
    write('DELETE FROM sessions WHERE token=?', (hashlib.sha256(request.cookies.get('rt_session','').encode()).hexdigest(),))
    response.delete_cookie('rt_session')
    return {'ok': True}



def experiment_state(scope, user_id=None):
    value=query('SELECT design,trace,status,updated FROM experiment_states WHERE scope=?',(scope,),one=True)
    return {'design':json.loads(value['design']),'trace':json.loads(value['trace']),'status':value['status'],'updated':value['updated']} if value else {'design':agent.ExperimentDesign().model_dump(),'trace':[],'status':'collecting'}


def save_experiment(scope,user_id,design,trace=None,status='collecting'):
    write("INSERT INTO experiment_states(scope,user_id,design,trace,status,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(scope) DO UPDATE SET design=excluded.design,trace=excluded.trace,status=excluded.status,updated=excluded.updated",(scope,user_id,json.dumps(design),json.dumps(trace or []),status,now()))


@app.get('/api/tasks/{tid}/design')
def get_design(tid: str,user=Depends(current_user)):
    row=own_task(tid,user);state=experiment_state(tid)
    return {**state,'assessment':agent.assess(state['design'],row['branch'],json.loads(row['files']),json.loads(row['config']))}


@app.put('/api/tasks/{tid}/design')
def set_design(tid: str,body: agent.ExperimentDesign,user=Depends(current_user)):
    with LOCK:
        own_task(tid,user)
        if tid in CHAT_TASKS:raise HTTPException(409,'Wait for the active Agent turn before editing experimental design.')
        value=body.model_dump();value['fact_sources']={k:'Confirmed in experimental design form' for k in ('analyte','biological_replicates','protein_samples','peptide_samples') if value.get(k) not in (None,'unknown',{})}
        save_experiment(tid,user['id'],value)
    return get_design(tid,user)


@app.post('/api/intake/inspect')
def inspect_intake_file(file: UploadFile = File(...),user=Depends(current_user)):
    """Inspect one header before branch selection. Never retain the uploaded dataset."""
    name=(file.filename or '').replace('\\','/').split('/')[-1][:200]
    suffix=Path(name).suffix.lower()
    if suffix not in ('.csv','.fa','.fasta','.faa'):raise HTTPException(422,'Choose a reporter CSV or FASTA.')
    folder=DATA/'intake';folder.mkdir(exist_ok=True)
    temp=folder/(uuid.uuid4().hex+'.upload');size=0
    try:
        with temp.open('wb') as f:
            while block:=file.file.read(1024*1024):
                size+=len(block)
                if size>LIMIT:raise HTTPException(413,'Maximum upload size is 100 MiB.')
                f.write(block)
        if not size:raise HTTPException(422,'Empty file.')
        if suffix!='.csv':
            with temp.open(encoding='utf-8-sig') as f:
                if not f.readline().startswith('>'):raise ValueError('FASTA must start with a sequence header.')
            kind='FASTA';candidates=['G2'];info={'format':'FASTA'}
        else:
            import csv
            with temp.open(encoding='utf-8-sig',newline='') as f:header=next(csv.reader(f),[])
            peptide=any(x in header for x in ('Peptide','Peptide Sequence','Sequence'))
            kind='peptide' if peptide else 'protein';candidates=['G2'] if peptide else ['P2','G2']
            info=inspect_csv('G2' if peptide else 'P2',temp,kind)
        result={'name':name,'kind':kind,'candidate_branches':candidates,'inspection':info,
                'note':'Header inspection only. Does not prove enrichment, N-glycosite identity or biological pairing. File bytes are discarded; upload again into the confirmed task.'}
        scope='intake:'+user['id']
        with LOCK:
            if scope in CHAT_TASKS:raise HTTPException(409,'Wait for experiment discussion before inspecting another file.')
            facts=experiment_state(scope)['design']
            # Keep only a bounded observation, never a filepath or uploaded content.
            facts['notes']=(facts['notes']+'\nHeader observation: '+kind+'; candidate branches '+','.join(candidates)+'. Confirm experiment target.').strip()[-4000:]
            save_experiment(scope,user['id'],facts)
        return result
    except (ValueError,UnicodeError) as exc:raise HTTPException(422,str(exc)[:300]) from None
    finally:
        temp.unlink(missing_ok=True);file.file.close()


@app.get('/api/intake/design')
def intake_design(user=Depends(current_user)):
    state=experiment_state('intake:'+user['id'])
    return {**state,'assessment':agent.assess(state['design']),'file_requirements':file_requirements()}

class NewTask(BaseModel):
    initial_intent: str = Field(default='', max_length=4000)
    name: str = Field(default='Untitled analysis', min_length=1, max_length=80)
    branch: str = Field(pattern='^(P2|G2)$')


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str | None = Field(default=None, min_length=1, max_length=80)
    deleted: bool | None = None


def task_public(row):
    row = dict(row)
    row.pop('user_id', None)
    row['config'] = branch_config(row['branch'], json.loads(row['config']))
    row['files'] = json.loads(row['files'])
    row['report_preferences']=REPORTS.preferences(row['id'])
    with LOCK:
        row['active_turn'] = ACTIVE_TURNS.get(row['id'])
    row['agent'] = experiment_state(row['id'], row.get('user_id'))
    row['runs'] = query('SELECT id,status,created,finished,error,stage,analysis_status,report_status FROM runs WHERE task_id=? ORDER BY created DESC', (row['id'],))
    return row


@app.get('/api/tasks')
def tasks(user=Depends(current_user)):
    return [task_public(x) for x in query('SELECT * FROM tasks WHERE user_id=? ORDER BY created DESC', (user['id'],))]


@app.post('/api/tasks')
def create_task(body: NewTask, user=Depends(current_user)):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, 'Task name cannot be blank.')
    if 'intake:'+user['id'] in CHAT_TASKS:raise HTTPException(409,'Wait for the current experiment discussion to finish before creating a task.')
    tid = uuid.uuid4().hex
    config = branch_config(body.branch, AnalysisConfig())
    with LOCK:
        if 'intake:'+user['id'] in CHAT_TASKS:raise HTTPException(409,'Wait for the current experiment discussion to finish before creating a task.')
        write('INSERT INTO tasks(id,user_id,name,branch,config,created) VALUES(?,?,?,?,?,?)', (tid, user['id'], name, body.branch, json.dumps(config), now()))
        if body.initial_intent.strip():
            write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'user',body.initial_intent.strip(),now()))
        write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)', (tid, 'assistant',
            'G2 selected: upload protein CSV, enriched peptide CSV and UniProt FASTA. Map protein control and peptide groups before validation.' if body.branch == 'G2' else
            'P2 selected: upload a protein CSV, name each condition and select Vehicle. All six reporters in every condition are required.', now()))
        inherited=experiment_state('intake:'+user['id'])['design']
        if body.initial_intent.strip() and body.initial_intent.strip()==inherited.get('notes','').strip():
            facts=inherited  # The welcome conversation was already collected; do not append it twice.
        else:
            facts=agent.extract_facts(body.initial_intent,inherited) if body.initial_intent.strip() else agent.ExperimentDesign().model_dump()
        save_experiment(tid,user['id'],facts)
        close_intake(user['id'],tid)
        return task_public(own_task(tid, user))


@app.get('/api/tasks/{tid}')
def get_task(tid: str, user=Depends(current_user)):
    result = task_public(own_task(tid, user))
    result['activity'] = {r['scope']:json.loads(r['last_turn']) for r in query('SELECT scope,last_turn FROM workbench_turns WHERE task_id=?',(tid,))}
    result['messages'] = query('SELECT id,role,content,created,context_run_id FROM messages WHERE task_id=? ORDER BY id', (tid,))
    # Render one-turn selections in the transcript but exclude them from model fallback history.
    for message in result["messages"]:
        if message["role"] in ("review_user","review_assistant"):
            message["role"]=message["role"].removeprefix("review_")
    with connect() as db:result['memory']=memory.read_memory(db,tid,user['id'])
    archived=query('SELECT payload FROM intake_archives WHERE task_id=? AND user_id=? ORDER BY created DESC LIMIT 1',(tid,user['id']),one=True)
    result['intake_history']=[{k:m[k] for k in ('id','role','content','created')} for m in json.loads(archived['payload'])['messages']] if archived else []
    return result


@app.patch('/api/tasks/{tid}')
def update_task(tid: str, body: TaskUpdate, user=Depends(current_user)):
    with LOCK:
        row = own_task(tid, user, True)
        if body.deleted:
            if tid in CHAT_TASKS:
                raise HTTPException(409,'Wait for the active assistant reply before moving this task to Trash.')
            busy = query("SELECT id FROM runs WHERE task_id=? AND status IN ('queued','running','cancelling')", (tid,))
            report_busy=REPORTS.query("SELECT report_jobs.id FROM report_jobs JOIN runs ON runs.id=report_jobs.run_id WHERE runs.task_id=? AND report_jobs.status IN ('queued','running')",(tid,))
            figures_busy=query("SELECT figure_jobs.run_id FROM figure_jobs JOIN runs ON runs.id=figure_jobs.run_id WHERE runs.task_id=? AND figure_jobs.status IN ('queued','running')",(tid,))
            if busy or report_busy or figures_busy:
                raise HTTPException(409, 'Cancel active analysis/report jobs and wait for figures before moving this task to Trash.')
        if body.name is not None:
            if not body.name.strip():
                raise HTTPException(422, 'Task name cannot be blank.')
            write('UPDATE tasks SET name=? WHERE id=?', (body.name.strip(), tid))
        if body.deleted is not None:
            write('UPDATE tasks SET deleted=? WHERE id=?', (int(body.deleted), tid))
    return {'ok': True}


@app.put('/api/tasks/{tid}/config')
def save_config(tid: str, config: AnalysisConfig, user=Depends(current_user)):
    with LOCK:
        row = own_task(tid, user)
        applicable = branch_config(row['branch'], config)
        write('UPDATE tasks SET config=? WHERE id=?', (json.dumps(applicable), tid))
    return applicable


@app.post('/api/tasks/{tid}/files/{slot}')
def upload(tid: str, slot: str, file: UploadFile = File(...), user=Depends(current_user)):
    row = own_task(tid, user)
    allowed = ('protein', 'peptide', 'fasta') if row['branch'] == 'G2' else ('protein',)
    if slot not in allowed:
        raise HTTPException(422, 'Unsupported input slot for this branch.')
    name = (file.filename or '').replace('\\','/').split('/')[-1]
    ext = Path(name).suffix.lower()
    if ext not in (('.fa','.fasta','.faa') if slot == 'fasta' else ('.csv',)):
        raise HTTPException(422, 'Use CSV for tables or .fa/.fasta/.faa for sequences.')
    folder = DATA / 'tasks' / tid
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (uuid.uuid4().hex + '.upload')
    size = 0
    try:
        with temp.open('wb') as handle:
            while block := file.file.read(1024*1024):
                size += len(block)
                if size > LIMIT:
                    raise HTTPException(413, 'Maximum upload size is 100 MiB per file.')
                handle.write(block)
        if not size:
            raise HTTPException(422, 'File is empty.')
        # Validate headers now, not an expensive full statistical run.
        try:
            if slot == 'fasta':
                with temp.open(encoding='utf-8-sig') as handle:
                    if not handle.readline().strip().startswith('>'):
                        raise ValueError('FASTA must start with a > header.')
                inspection = {'format': 'FASTA'}
            else:
                inspection = inspect_csv(row['branch'], temp, slot)
        except Exception as exc:
            raise HTTPException(422, f'Input validation failed: {exc}') from exc
        with LOCK:
            row = own_task(tid, user)
            files = json.loads(row['files'])
            target = folder / (slot + ('.fasta' if slot == 'fasta' else '.csv'))
            temp.replace(target)
            files[slot] = {'name': name[:200], 'size': size, 'inspection': inspection}
            write('UPDATE tasks SET files=? WHERE id=?', (json.dumps(files), tid))
    finally:
        temp.unlink(missing_ok=True)
        file.file.close()
    return files[slot]


def task_files(row):
    return {slot: str(DATA / 'tasks' / row['id'] / (slot + ('.fasta' if slot == 'fasta' else '.csv')))
            for slot in json.loads(row['files'])}


@app.post('/api/tasks/{tid}/example')
def load_example(tid: str, user=Depends(current_user)):
    """Copy bundled synthetic data into this user's task, never research data."""
    with LOCK:
        row = own_task(tid, user)
        if json.loads(row['files']):
            raise HTTPException(409, 'Load synthetic data in an empty task to preserve your uploaded files.')
        branch = row['branch']
        folder = DATA/'tasks'/tid
        folder.mkdir(parents=True, exist_ok=True)
        source = ROOT/'examples'
        sources = {'protein': source/f'{branch.lower()}_protein.csv'}
        if branch == 'G2':
            sources.update(peptide=source/'g2_peptide.csv', fasta=source/'g2_sequences.fasta')
        files = {}
        for slot, path in sources.items():
            dest = folder/(slot+('.fasta' if slot=='fasta' else '.csv'))
            shutil.copyfile(path,dest)
            files[slot] = {'name':path.name, 'size':path.stat().st_size,
                           'synthetic':True,'inspection':inspect_csv(branch,dest,slot) if slot != 'fasta' else {'format':'FASTA'}}
        configs = json.loads((source/'configs.json').read_text(encoding='utf-8'))
        cfg = AnalysisConfig(**configs[branch])
        write('UPDATE tasks SET files=?,config=? WHERE id=?',(json.dumps(files),json.dumps(branch_config(branch,cfg)),tid))
    return task_public(own_task(tid,user))


@app.post('/api/tasks/{tid}/validate')
def preflight(tid: str, user=Depends(current_user)):
    with LOCK:
        row = own_task(tid, user)
        result = design_report(row['branch'], AnalysisConfig.model_validate_json(row['config']), task_files(row))
    result['design_assessment']=agent.assess(experiment_state(tid)['design'],row['branch'],json.loads(row['files']),json.loads(row['config']))
    result['errors'].extend(result['design_assessment']['issues'])
    result['ok']=not result['errors']
    return result


def review_snapshot(row):
    files=task_files(row)
    value={'branch':row['branch'],'config':branch_config(row['branch'],AnalysisConfig.model_validate_json(row['config'])),
           'files':{k:{'name':json.loads(row['files'])[k]['name'],'sha256':file_hash(v),'size':Path(v).stat().st_size} for k,v in files.items()},
           'design':experiment_state(row['id'])['design'],'report_preferences':REPORTS.preferences(row['id'])}
    value['statistical_method'] = ('Paired limma, right-tailed SG > matched PQE' if row['branch']=='G2'
                                   else 'Joint paired limma, two-sided treatment vs Vehicle')
    value['pipeline_sha256'] = file_hash(PIPELINES[row['branch']])
    fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return value,fingerprint


@app.post('/api/tasks/{tid}/review')
def review_run(tid: str,user=Depends(current_user)):
    with LOCK:
        row=own_task(tid,user)
        check=preflight(tid,user)
        if not check['ok']:raise HTTPException(422,' '.join(check['errors']))
        snapshot,fingerprint=review_snapshot(row)
        token=secrets.token_urlsafe(32)
        write('INSERT INTO run_reviews(token,task_id,user_id,fingerprint,created) VALUES(?,?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),tid,user['id'],fingerprint,now()))
    return {**snapshot,'token':token,'expires_in':600,'preflight':check,'pairing':check['pairing'],
            'note':'Confirm this exact design, file hashes and saved configuration. Any change requires a new review.'}


class RunConfirmation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    review_token: str=Field(min_length=20,max_length=128)


@app.post('/api/tasks/{tid}/runs')
def start_run(tid: str, body: RunConfirmation | None = None, user=Depends(current_user)):
    with LOCK:
        row = own_task(tid, user)
        if body:
            previous=query('SELECT * FROM run_reviews WHERE token=? AND task_id=? AND user_id=?',(hashlib.sha256(body.review_token.encode()).hexdigest(),tid,user['id']),one=True)
            if previous and previous['consumed'] and previous.get('run_id'):
                prior=own_run(previous['run_id'],user)
                if prior['status'] in ('cancelled','failed','interrupted','timed_out'):raise HTTPException(409,'This review was consumed by run '+prior['id']+'. Prepare a new review to retry analysis.')
                return {'id':prior['id'],'status':prior['status'],'duplicate':True}
        busy = query("SELECT id FROM runs WHERE task_id=? AND status IN ('queued','running','cancelling')", (tid,))
        if busy:
            raise HTTPException(409, 'This task already has an active run.')
        if len(query("SELECT id FROM runs WHERE status IN ('queued','running','cancelling')")) >= 10:
            raise HTTPException(429, 'Local queue is full (10 active runs). Try later.')
        if len(query("SELECT id FROM runs WHERE user_id=? AND status IN ('queued','running','cancelling')", (user['id'],))) >= 2:
            raise HTTPException(429, 'Maximum two queued/running tasks per account.')
        config = AnalysisConfig.model_validate_json(row['config'])
        files = task_files(row)
        try:
            validate_inputs(row['branch'], config, files)
        except Exception as exc:
            raise HTTPException(422, str(exc)) from exc
        assessment=agent.assess(experiment_state(tid)['design'],row['branch'],json.loads(row['files']),json.loads(row['config']))
        if assessment['issues']:raise HTTPException(422,' '.join(assessment['issues']))
        if body is None:raise HTTPException(422,'Review the configuration and confirm before running.')
        ticket=query('SELECT * FROM run_reviews WHERE token=? AND task_id=? AND user_id=?',(hashlib.sha256(body.review_token.encode()).hexdigest(),tid,user['id']),one=True)
        if not ticket or ticket['consumed'] or now()-ticket['created']>600:raise HTTPException(409,'Review expired or already used. Review again.')
        snapshot,fingerprint=review_snapshot(row)
        if fingerprint!=ticket['fingerprint']:raise HTTPException(409,'Inputs, design or parameters changed after review. Review again.')
        rid = uuid.uuid4().hex
        folder = run_path(rid)
        (folder / 'inputs').mkdir(parents=True)
        frozen = {}
        try:
            for slot, path in files.items():
                dest = folder / 'inputs' / Path(path).name
                shutil.copyfile(path, dest)
                frozen[slot] = str(dest)
            manifest = {'run_id': rid, 'task_id': tid, 'branch': row['branch'], 'config': branch_config(row['branch'], config),
                        'files': frozen, 'input_sha256': {k: file_hash(v) for k,v in frozen.items()},
                        'pipeline_sha256': file_hash(PIPELINES[row['branch']]), 'native_engine_sha256':{str(p.relative_to(ROOT)):file_hash(p) for p in sorted((ROOT/'pipelines/native').rglob('*.py'))}, 'platform_version': VERSION, 'design':snapshot['design'], 'auto_model_report':snapshot['report_preferences']['auto_model'], 'report_language':snapshot['report_preferences']['language'], 'preflight':preflight(tid,user), 'review_fingerprint':fingerprint, 'created': now()}
            (folder / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            write('INSERT INTO runs(id,task_id,user_id,status,created) VALUES(?,?,?,?,?)', (rid, tid, user['id'], 'queued', now()))
            write('UPDATE run_reviews SET consumed=1,run_id=? WHERE token=?',(rid,ticket['token']))
        except Exception:
            shutil.rmtree(folder)
            raise
        WAKE.set()
    return {'id': rid, 'status': 'queued'}


@app.get('/api/runs/{rid}')
def get_run(rid: str, user=Depends(current_user)):
    # Read related task states under the same lock used by queue transitions.
    # Filesystem inspection below can be slow; it must not mix two state snapshots.
    with LOCK:
        row = own_run(rid, user)
        job=query('SELECT status,error FROM figure_jobs WHERE run_id=?',(rid,),one=True)
        report_jobs=REPORTS.latest(rid)
        for report_job in report_jobs.values():
            if report_job:report_job.pop('user_id',None);report_job['waiting_for']=REPORTS.dependency(report_job) if report_job['status']=='queued' else None
    folder = run_path(rid)
    log_path = folder / 'execution.log'
    log = ''
    if log_path.is_file():
        with log_path.open('rb') as handle:
            handle.seek(max(0, os.fstat(handle.fileno()).st_size - 65536))
            log = handle.read().decode('utf-8', errors='replace')
    row.pop('user_id', None)
    stages = re.findall(r'Stage \d+/\d+[^\r\n]*', log)
    if row['status'] == 'running' and row['analysis_status'] != 'succeeded' and stages:
        row['stage'] = stages[-1]
    row['log'] = log
    # Publication workers atomically rename *.tmp while the UI polls.
    # Use one stat for type and size, and tolerate a replaced generation.
    row['artifacts'] = []
    for path in sorted(folder.rglob('*')):
        relative = path.relative_to(folder)
        if (path.name == 'archive.zip' or path.suffix == '.tmp' or
            'report_jobs' in relative.parts or
            (path.parent.name == 'inputs' and path.suffix in ('.csv','.fasta'))):
            continue
        try:
            details = path.stat(follow_symlinks=False)
        except (FileNotFoundError,NotADirectoryError):
            continue
        if stat.S_ISREG(details.st_mode):
            row['artifacts'].append({'path':relative.as_posix(),'size':details.st_size})
    row['summary'] = json.loads((folder/'summary.json').read_text(encoding='utf-8')) if (folder/'summary.json').is_file() else None
    manifest_path = folder/'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
    row['frozen_config'] = manifest.get('config')
    row['report_jobs']=report_jobs
    row['report_versions']=[json.loads(v['metadata']) for v in query('SELECT metadata FROM report_versions WHERE run_id=? ORDER BY created DESC',(rid,))]
    row['figures_status']=job['status'] if job else 'not_started'
    row['figures_error']=job['error'] if job else None
    fm=folder/'publication_figures/figure_manifest.json'
    row['figure_manifest']=json.loads(fm.read_text(encoding='utf-8')) if fm.is_file() and row['figures_status'] not in ('queued','running') else None
    im=folder/'interpretation_metadata.json'
    row['interpretation_metadata']=json.loads(im.read_text(encoding='utf-8')) if im.is_file() else None
    row['platform_version'] = manifest.get('platform_version', 'unknown')
    row['input_sha256'] = manifest.get('input_sha256', {})
    stage_names = list(dict.fromkeys(stages))
    row['stages'] = [{'name':name,'state':('complete' if i<len(stage_names)-1 or row['analysis_status']=='succeeded' else 'running' if row['status']=='running' else row['status'])} for i,name in enumerate(stage_names)]
    event_path=folder/'events.jsonl'
    if event_path.is_file():
        records=[]
        for line in event_path.read_text(encoding='utf-8').splitlines():
            try:records.append(json.loads(line))
            except ValueError:continue
        observed={};started={}
        for event in records:
            if event['type'] in ('stage_started','stage_completed','stage_failed'):
                if event['type']=='stage_started':started[event['stage']]=event.get('time')
                observed[event['stage']]={'name':event['stage'],'state':{'stage_started':'running','stage_completed':'complete','stage_failed':'failed'}[event['type']],'error':event.get('error'),'duration_seconds':round(event['time']-started[event['stage']],3) if event['type']!='stage_started' and started.get(event['stage']) is not None and event.get('time') is not None else None}
        row['stages']=list(observed.values())
        if row['status'] not in ACTIVE:
            for stage in row['stages']:
                if stage['state']=='running':stage['state']=row['status']
        row['warnings']=[x for x in records if x['type']=='warning'][-50:]
        row['event_source']='events.jsonl'
    if row['status']=='queued':
        row['queue_position'] = len(query("SELECT id FROM runs WHERE status='queued' AND (created < ? OR (created = ? AND id <= ?))",(row['created'],row['created'],rid)))
    return row


@app.post('/api/runs/{rid}/cancel')
def cancel_run(rid: str, user=Depends(current_user)):
    with LOCK:
        row = own_run(rid, user)
        if row['status'] == 'queued':
            write("UPDATE runs SET status='cancelled',analysis_status='cancelled',report_status='skipped',finished=? WHERE id=?", (now(), rid))
        elif row['status'] == 'running':
            write("UPDATE runs SET status='cancelling' WHERE id=?", (rid,))
    return {'ok': True}


@app.get('/api/runs/{rid}/download')
def download(rid: str, path: str | None = None, user=Depends(current_user)):
    row = own_run(rid, user)
    folder = run_path(rid).resolve()
    if path is not None:
        target = (folder/path).resolve()
        if not target.is_relative_to(folder) or not target.is_file():
            raise HTTPException(404, 'Artifact not found.')
        return FileResponse(target, filename=target.name, media_type='application/octet-stream')
    job=query('SELECT status FROM figure_jobs WHERE run_id=?',(rid,),one=True)
    if row['status'] in ACTIVE or (job and job['status'] in ('queued','running')) or any(j and j['status'] in ('queued','running') for j in REPORTS.latest(rid).values()):
        raise HTTPException(409, 'Wait for analysis, figures and report jobs to complete or cancel before downloading the archive.')
    with LOCK:
        archive = folder/'archive.zip'
        if not archive.exists():
            temp = folder/'archive.tmp'
            with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as z:
                for p in sorted(folder.rglob('*')):
                    if p.is_file() and p.name not in ('archive.zip','archive.tmp') and 'report_jobs' not in p.relative_to(folder).parts:
                        z.write(p, p.relative_to(folder))
            temp.replace(archive)
    return FileResponse(archive, filename=f'RefinedTPP-{rid[:8]}.zip')


@app.get('/api/runs/{rid}/preview')
def preview(rid: str, name: str, version: str|None=None, user=Depends(current_user)):
    own_run(rid, user)
    if Path(name).name != name or not name.endswith('.png'):
        raise HTTPException(404, 'Preview not found.')
    base=run_path(rid)
    if version:
        if not query('SELECT id FROM report_versions WHERE id=? AND run_id=?',(version,rid),one=True):raise HTTPException(404,'Report version not found.')
        base=base/'report_versions'/version
    path = __import__('backend.fs_paths',fromlist=['io_path']).io_path(base/'previews'/name)
    if not path.is_file():
        raise HTTPException(404, 'Preview not found.')
    return FileResponse(path, media_type='image/png')


@app.post('/api/runs/{rid}/report')
def retry_report(rid: str,user=Depends(current_user)):
    row=own_run(rid,user)
    if row['analysis_status']!='succeeded' or row['status'] in ACTIVE:raise HTTPException(409,'Complete analysis first.')
    return public_report_job(REPORTS.enqueue(rid,'facts',user['id']))


def public_report_job(job):
    return {k:v for k,v in job.items() if k!='user_id'}


@app.get('/api/runs/{rid}/reports')
def report_status(rid: str,user=Depends(current_user)):
    own_run(rid,user)
    jobs=REPORTS.latest(rid)
    return {k:({**public_report_job(v),'waiting_for':REPORTS.dependency(v) if v['status']=='queued' else None} if v else None) for k,v in jobs.items()}


@app.post('/api/runs/{rid}/reports/{job_id}/cancel')
def cancel_report(rid: str,job_id: str,user=Depends(current_user)):
    own_run(rid,user)
    job=REPORTS.query('SELECT * FROM report_jobs WHERE id=? AND run_id=?',(job_id,rid),one=True)
    if not job:raise HTTPException(404,'Report job not found.')
    return public_report_job(REPORTS.cancel(job_id))


class ReportPreferences(BaseModel):
    model_config=ConfigDict(extra='forbid')
    auto_model: bool=False
    language: str=Field(default='en',pattern='^(en|zh)$')


@app.put('/api/tasks/{tid}/report-preferences')
def set_report_preferences(tid: str,body:ReportPreferences,user=Depends(current_user)):
    with LOCK:
        own_task(tid,user)
        write('INSERT INTO report_preferences(task_id,auto_model,language) VALUES(?,?,?) ON CONFLICT(task_id) DO UPDATE SET auto_model=excluded.auto_model,language=excluded.language',(tid,int(body.auto_model),body.language))
    return REPORTS.preferences(tid)


class ChatMessage(BaseModel):
    selection: workbench.Selection | None = None
    text: str = Field(min_length=1, max_length=4000)
    run_id: str | None = Field(default=None, max_length=64)
    thinking: str | None = Field(default=None, pattern='^(enabled|disabled)$')


@app.post('/api/tasks/{tid}/chat')
def chat(tid: str, body: ChatMessage, user=Depends(current_user)):
    return chat_impl(tid, body, user)

def chat_impl(tid, body, user, emit=None):
    with LOCK:
        own_task(tid,user)
        if body.run_id and own_run(body.run_id,user)['task_id'] != tid:
            raise HTTPException(404,'Run not found in this task.')
        if tid in CHAT_TASKS: raise HTTPException(409,'This task already has an active assistant request.')
        CHAT_TASKS.add(tid)
        ACTIVE_TURNS[tid] = dict(scope=body.run_id or '', started=now(), phase='connecting', steps=[])
    started=time.monotonic()
    steps=[]
    def update(event):
        kind=event.get("type")
        if kind in ("agent_state","tool") and len(steps)<30:
            steps.append(str(event.get("name",""))[:80])
        phase={'thinking':'thinking','delta':'composing','tool':'tool','agent_state':'tool'}.get(kind)
        if phase and (phase=='tool' or ACTIVE_TURNS[tid]['phase']!=phase):
            with LOCK:
                ACTIVE_TURNS[tid]={**ACTIVE_TURNS[tid], 'phase':phase, 'steps':steps.copy()}
        if emit:emit(event)
    outcome="failed"
    try:
        response=_chat_impl(tid,body,user,update if emit else None)
        if not emit:steps.extend(response.get("tools",[])[:30])
        outcome="completed"
        return response
    finally:
        try:
            if not body.run_id or query("SELECT 1 FROM runs WHERE id=? AND task_id=? AND user_id=?",(body.run_id,tid,user["id"])):
                event=dict(status=outcome,seconds=round(time.monotonic()-started,2),steps=steps,finished=now())
                write("INSERT OR REPLACE INTO workbench_turns VALUES(?,?,?)",(tid,body.run_id or "",json.dumps(event)))
        finally:
            with LOCK:
                ACTIVE_TURNS.pop(tid,None)
                CHAT_TASKS.discard(tid)


def _chat_impl(tid,body,user,emit=None):
    row=own_task(tid,user)
    context={'file_requirements':file_requirements(row['branch']),'branch':row['branch'],'saved_config':json.loads(row['config']),'input_files':json.loads(row['files'])}
    if body.run_id:
        chosen=own_run(body.run_id,user)
        if chosen['task_id']!=tid:raise HTTPException(404,'Run not found in this task.')
    # Evidence-only turns never enter the design graph or mutate experiment memory.
    if body.selection:
        if not body.run_id:
            raise HTTPException(422,"A selection requires a run.")
        evidence=workbench.resolve(body.selection,user["id"],chosen,row["branch"],run_path(body.run_id))
        if emit:emit({"type":"tool","name":"verify_selected_row"})
        answer=workbench.describe(evidence, bool(re.search(r"[一-鿿]",body.text)))
        if body.selection.model:
            if not assistant.available():
                raise HTTPException(409,"The selected model is not available.")
            try:
                response,_=assistant.respond([],body.text,{"stage":"selection","selected_evidence":evidence},actions=None,emit=emit)
            except Exception:
                raise HTTPException(502,"Selection review failed. Try local facts instead.") from None
            answer+="\n\nModel interpretation\n\n"+response
        own_task(tid,user)
        with connect() as db:
            for role,content in (("review_user",body.text),("review_assistant",answer)):
                db.execute("INSERT INTO messages(task_id,role,content,created,context_run_id) VALUES (?,?,?,?,?)",(tid,role,content,now(),body.run_id))
        return {"role":"assistant","content":answer,"mode":"model" if body.selection.model else "rules","tools":["verify_selected_row"]}
    if re.match(r"^/pubmed(?:\s|$)",body.text.strip(),re.I):
        return _respond_impl(tid,body,user,emit)
    def provider(state):
        result=_respond_impl(tid,body,user,emit,state)
        return result['content'],result['tools']
    try:
        state=agent.run_turn(body.text,experiment_state(tid)['design'],context,provider,lambda:preflight(tid,user),emit)
    except Exception:
        facts=agent.extract_facts(body.text,experiment_state(tid)['design'])
        save_experiment(tid,user['id'],facts,status='reply_failed')
        raise
    with connect() as db:memory.update_memory(db,tid,user['id'],state['design'])
    save_experiment(tid,user['id'],state['design'],state['trace'],'awaiting_review' if state['intent']=='run_review' else 'needs_information' if state['assessment']['issues'] or state['assessment']['questions'] else 'ready')
    return {'role':'assistant','content':state['answer'],'mode':'model' if assistant.available() else 'rules','tools':state['trace']}


def _respond_impl(tid, body, user, emit=None, agent_state=None):
    row = own_task(tid, user)
    branch = row['branch']
    latest = query('SELECT id,status FROM runs WHERE task_id=? ORDER BY created DESC LIMIT 1', (tid,), one=True)
    most_recent = latest
    if body.run_id:
        selected = own_run(body.run_id,user)
        if selected['task_id'] != tid: raise HTTPException(404,'Run not found in this task.')
        latest = {k:selected[k] for k in ('id','status')}
    text = body.text.lower()
    trace = []
    model_mode = assistant.available()
    if re.match(r"^/pubmed(?:\s|$)",text.strip()):
        if emit:emit({"type":"tool","name":"search_pubmed"})
        try:answer = pubmed_mcp.command(body.text,strict=True)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        trace.append("PubMed MCP")
        model_mode = False
    elif model_mode:
        summary_path = run_path(latest['id'])/'summary.json' if latest else None
        summary = json.loads(summary_path.read_text(encoding='utf-8')) if summary_path and summary_path.is_file() else None
        context = {'file_requirements':file_requirements(branch),'branch':branch, 'config':json.loads(row['config']),
                   'input_slots':list(json.loads(row['files'])), 'latest_run':most_recent, 'selected_run':latest, 'recorded_summary_run_id':latest['id'] if latest else None,'recorded_summary':summary, 'result_tables':[x['path'] for x in get_run(latest['id'],user)['artifacts'] if '/tables/' in x['path'] and x['path'].endswith(('.csv','.tsv'))] if latest else []}
        if agent_state:context.update({k:v for k,v in agent_state['context'].items() if k in ('experiment_design','design_assessment','requested_action','preflight')})
        if latest:context['figure_evidence']=get_run(latest['id'],user).get('figure_manifest')
        context['saved_config'] = context['config']
        context['config_source'] = 'saved task configuration; unsaved browser edits are unavailable'
        if latest:
            frozen_path = run_path(latest['id'])/'manifest.json'
            context['selected_run_config'] = json.loads(frozen_path.read_text(encoding='utf-8'))['config'] if frozen_path.is_file() else None
            context['selected_run_config_source'] = f"runs/{latest['id']}/manifest.json"
        if most_recent:
            frozen_path = run_path(most_recent['id'])/'manifest.json'
            context['latest_run_config'] = json.loads(frozen_path.read_text(encoding='utf-8'))['config'] if frozen_path.is_file() else None
            context['latest_run_config_source'] = f"runs/{most_recent['id']}/manifest.json"
        with connect() as db:context['task_memory']=memory.read_memory(db,tid,user['id'])
        context['agent_policy']=policy_metadata()
        context['current_message_language']='Chinese' if re.search(r'[\u4e00-\u9fff]',body.text) else 'English'
        context['_thinking_mode']=body.thinking or assistant.thinking_config()[0]
        key=assistant.provider_key(context['_thinking_mode'])
        turns=query('SELECT messages FROM provider_turns WHERE task_id=? AND provider_key=? AND context_run_id IS ? ORDER BY id DESC LIMIT 4',(tid,key,latest['id'] if latest else None))[::-1]
        history=[(v if isinstance(v,dict) else {'_chat_messages':v}) for t in turns for v in [json.loads(t['messages'])]] if turns else query("SELECT role,content FROM messages WHERE task_id=? AND context_run_id IS ? AND role IN ('user','assistant') ORDER BY id DESC LIMIT 8",(tid,latest['id'] if latest else None))[::-1]
        try:
            pubmed_calls = 0
            def actions(name, args):
                nonlocal pubmed_calls
                if name == 'search_pubmed':
                    if pubmed_calls >= 2: raise ValueError('PubMed limit reached for this turn.')
                    pubmed_calls += 1
                    return pubmed_mcp.agent_search(body.text,args)
                if name == 'propose_experiment_design':
                    patch=json.loads(args['patch_json'])
                    if not isinstance(patch,dict) or not patch or not set(patch)<={'analyte','biological_replicates','protein_samples','peptide_samples','unsupported','notes'}:raise ValueError('Unsupported experimental design fields.')
                    before=(agent_state or {}).get('design',experiment_state(tid)['design'])
                    proposal=agent.ExperimentDesign.model_validate({**before,**patch}).model_dump()
                    card={'patch':patch,'design':proposal,'reason':args['reason'],'source':'Model suggestion, pending user confirmation','changes':[{'field':k,'before':before.get(k),'after':v} for k,v in patch.items()]}
                    write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'design_proposal',json.dumps(card),now()))
                    return {'status':'proposed_for_review','note':'Design is not saved until the user explicitly confirms. Analysis parameters remain unchanged.'}
                if name == 'get_experiment_design':return context.get('experiment_design',{})
                if name == 'request_report_generation':
                    if not latest:raise ValueError('Select a completed run first.')
                    requested=bool(re.search(r'(?:生成|重建|重新出|重试).{0,8}(?:报告|解读)|(?:generate|rebuild|retry|create).{0,20}(?:report|interpretation)',body.text,re.I))
                    denied=bool(re.search(r'不要|先别|暂不|do not|don.t',body.text,re.I))
                    if not requested or denied:return {'status':'not_requested','note':'A report-generation request must be explicit.'}
                    target=own_run(latest['id'],user)
                    if target['analysis_status']!='succeeded':raise ValueError('Analysis must finish before reports are generated.')
                    kind=args['kind']
                    if kind not in ('facts','interpretation'):raise ValueError('Choose facts or interpretation.')
                    return {**public_report_job(REPORTS.enqueue(latest['id'],kind,user['id'],language='zh' if re.search(r'中文|Chinese',body.text,re.I) else None)),'note':'Queued only. No new analysis was launched; query report status for completion.'}
                if name == 'read_run_evidence':return {'run':latest,'summary':context.get('recorded_summary'),'figures':context.get('figure_evidence'),'frozen_config':context.get('selected_run_config'),'reports':report_status(latest['id'],user) if latest else None}
                if name == 'request_figure_redraw':
                    if not latest:raise ValueError('Select a completed run first.')
                    return replot(latest['id'],user)
                if name == 'validate_current_inputs':
                    return preflight(tid, user)
                if name == 'request_analysis_run':
                    if agent_state and agent_state['intent']!='run_review':return {'status':'not_requested','note':'No explicit request to launch analysis; do not prepare run cards for result questions or negated requests.'}
                    result = preflight(tid, user)
                    if agent_state and agent_state['assessment']['issues']:return {'status':'design_needs_attention','issues':agent_state['assessment']['issues']}
                    if not result['ok']: return {'status':'inputs_need_attention','preflight':result}
                    write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',
                          (tid,'run_review','Inputs passed preflight. Review the configuration and confirm to launch a new analysis.',now()))
                    return {'status':'awaiting_user_run_confirmation','preflight':result}
                if name == 'summarize_result_table':
                    if not latest:raise ValueError('No selected run is available.')
                    return table_facts(run_path(latest['id']),args['path'],args['query'])
                if name == 'read_result_table':
                    if not latest:
                        raise ValueError('No run is available.')
                    result = result_table(latest['id'],args['path'],0,args['query'],user)
                    # Bound model context separately from the interactive table viewer.
                    from backend.evidence import excerpt_indices
                    indices = excerpt_indices(result['columns'])
                    return {'path':args['path'],'total':result['total'],'columns':[result['columns'][i] for i in indices],
                            'rows':[[str(row[i])[:250] if i<len(row) else '' for i in indices] for row in result['rows'][:20]],'limit':20}
                patch = json.loads(args['patch_json'])
                if not isinstance(patch, dict) or not patch:
                    raise ValueError('Expected a nonempty configuration object.')
                allowed = set(branch_config(branch, AnalysisConfig.model_validate_json(row['config'])))
                if not set(patch).issubset(allowed):
                    raise ValueError('Configuration contains fields outside this branch.')
                proposed = AnalysisConfig(**{**json.loads(row['config']), **patch})
                before=json.loads(row['config'])
                proposal = {'patch':patch, 'configuration':branch_config(branch,proposed),'source':'model suggestion','reason':args.get('reason','Requested configuration adjustment; verify experimental suitability.'),'changes':[{'field':k,'before':before.get(k),'after':v} for k,v in patch.items()]}
                write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',
                      (tid,'proposal',json.dumps(proposal),now()))
                return {'status':'proposed_for_review','patch':patch,'note':'User must select Apply proposal. Existing runs are unchanged.'}
            def audited_action(name,args):
                started=time.monotonic();status='succeeded'
                try:
                    validate_tool(name,args);own_task(tid,user)
                    if latest:own_run(latest['id'],user)
                    return actions(name,args)
                except Exception:
                    status='failed';raise
                finally:
                    write('INSERT INTO tool_audit(task_id,user_id,run_id,tool,status,duration,created) VALUES(?,?,?,?,?,?,?)',(tid,user['id'],latest['id'] if latest else None,name,status,time.monotonic()-started,now()))
            answer,trace = assistant.respond(history,body.text,context,audited_action,emit)
        except Exception as exc:
            raise HTTPException(502, str(exc)[:300]) from exc
        if context.get('_provider_turn'):
            write('INSERT INTO provider_turns(task_id,provider_key,messages,created,context_run_id) VALUES(?,?,?,?,?)',
                  (tid,key,json.dumps(context['_provider_turn']),now(),latest['id'] if latest else None))
        answer = 'Model assistant · ' + os.environ['OPENAI_MODEL'] + '\n\n' + answer
    elif agent_state and agent_state['intent'] in ('run_review','validation'):
        check=agent_state['context'].get('preflight') or preflight(tid,user)
        issues=check['errors']+agent_state['assessment']['issues']
        if issues:answer='Analysis cannot start yet:\n'+'\n'.join(dict.fromkeys(issues))
        elif agent_state['intent']=='run_review':
            write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'run_review','Review files, experimental design and saved parameters before confirming execution.',now()))
            answer='Run review is ready; analysis has not started. Select Review & launch analysis.'
        else:answer='Input checks passed.\n'+'\n'.join(check['warnings'])+'\nChecks do not change results. The scientific program selects the statistical route.'
    elif (agent_state and agent_state['intent']=='results' or any(x in text for x in ('result','report','结果','报告'))) and latest:
        file = run_path(latest['id'])/'summary.json'
        if file.is_file():
            summary = json.loads(file.read_text(encoding='utf-8'))
            answer = f"Run {latest['id'][:8]}: {latest['status']}. Recorded statistical route: {summary['statistical_route']}.\n" + '\n'.join(f'{k}: {v}' for k,v in summary['counts'].items()) + '\nDownload the full tables and execution report from Results.'
        else:
            answer = f"Latest run status: {latest['status']}. No completed summary is available. See the run log and any partial outputs in Results."
    elif any(x in text for x in ('cv', 'threshold', '参数', '阈值')):
        cfg = json.loads(row['config'])
        answer = f"Current raw-Rm CV threshold: {cfg['cv_threshold']}; BH correction: {cfg['apply_bh']}. The mean ΔRm effect threshold stays fixed at 0.10 in your original script. Edit Parameters, save, then start a new run; previous runs keep their frozen settings."
    elif any(x in text for x in ('error', 'fail', '错误', '报错')):
        detail = query('SELECT error FROM runs WHERE task_id=? AND id=?', (tid,latest['id']), one=True) if latest else None
        answer = (detail['error'] if detail and detail['error'] else 'No recorded execution error. Validate Inputs checks the mapping and headers; full numeric checks run during execution.')
    else:
        answer = ('G2 links site evidence to protein PQEs by UniProt accession, not peptide Protein Group numbers. New G2 analyses use paired limma with a right-tailed test of normalized Site Group Rm > matched PQE Rm. Normality is descriptive QC. Significant Site Groups require all three ΔRm values > 0, mean ΔRm > 0.10, and p/BH-FDR < 0.05.' if branch == 'G2' else
                  'P2 uses Vehicle-anchored normalization and compares matched biological replicates. New P2 analyses fit all conditions jointly with paired limma and two-sided treatment minus Vehicle contrasts. Normality is descriptive QC. Significance requires same-sign replicate ΔRm, |mean ΔRm| > 0.10, and p/BH-FDR < 0.05.')
        if agent_state and (not latest or agent_state['intent'] in {'validation','run_review'}
                            or re.search(r'design|mapping|sample|replicate|设计|样本|重复|映射',text)):
            assessment=agent_state['assessment']
            answer+='\n\nExperimental design checks:\n'+'\n'.join(assessment['reasons']+assessment['issues']+assessment['questions'])
            mapping=assessment['suggested_protein_mapping']
            ids={v['id'] for v in json.loads(row['files']).get('protein',{}).get('inspection',{}).get('samples',[])}
            if branch=='P2' and mapping and set(mapping)<=ids:
                try:
                    proposed=AnalysisConfig(**{**json.loads(row['config']),'protein_samples':{**json.loads(row['config']).get('protein_samples',{}),**mapping}})
                    write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)',(tid,'proposal',json.dumps({'patch':{'protein_samples':proposed.protein_samples},'configuration':branch_config(branch,proposed),'reason':'Explicit user Sample assignments; review before saving.','source':'User statement','changes':[{'field':'protein_samples','before':json.loads(row['config']).get('protein_samples',{}),'after':proposed.protein_samples}]}),now()))
                    answer+='\nSample mapping proposed for review. Apply and save explicitly; no settings have changed.'
                except ValueError:pass
        answer += '\nLocal rules mode. Review parameter changes and start runs in the workspace.'
    with LOCK:
        own_task(tid, user)
        if trace:
            write('INSERT INTO messages(task_id,role,content,created) VALUES(?,?,?,?)', (tid,'tool','Tool activity: '+', '.join(trace)+' · authenticated task tools',now()))
        for role, content in [('user',body.text),('assistant',answer)]:
            write('INSERT INTO messages(task_id,role,content,created,context_run_id) VALUES(?,?,?,?,?)', (tid,role,content,now(),latest['id'] if latest else None))
    return {'role': 'assistant', 'content': answer, 'mode': 'model' if model_mode else 'rules', 'tools':trace}



@app.post('/api/tasks/{tid}/chat/stream')
def stream_chat(tid: str, body: ChatMessage, user=Depends(current_user)):
    own_task(tid, user)
    import queue
    events = queue.Queue()
    def execute():
        try:
            answer = chat_impl(tid, body, user, events.put)
            events.put({'type':'done','message':answer})
        except Exception as exc:
            events.put({'type':'error','message':str(getattr(exc,'detail',exc))[:300]})
        finally:
            events.put(None)
    threading.Thread(target=execute, daemon=True).start()
    def generate():
        while True:
            try:
                event = events.get(timeout=10)
            except queue.Empty:
                yield ': keepalive\n\n'
                continue
            if event is None:
                break
            yield 'data: '+json.dumps(event, ensure_ascii=False)+'\n\n'
    return StreamingResponse(generate(), media_type='text/event-stream', headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

@app.get('/api/health')
def health():
    return {'ok': True, 'version': VERSION, 'revision':'v1.0.0','agent_policy':policy_metadata(),'schema_version':migrations.SCHEMA_VERSION, 'orchestrator':'LangGraph', 'workers': 1, 'assistant': 'model' if assistant.available() else 'rules', 'protocol':assistant.protocol(), 'model':os.environ.get('OPENAI_MODEL') if assistant.available() else None, 'thinking':assistant.thinking_config()[0], 'thinking_supported':assistant.protocol()=='chat' and 'deepseek.com' in os.environ.get('OPENAI_BASE_URL','').lower()}



@app.get('/api/tasks/{tid}/files/{slot}/preview')
def input_preview(tid: str, slot: str, user=Depends(current_user)):
    row = own_task(tid, user)
    if slot not in ('protein', 'peptide'):
        raise HTTPException(422, 'Choose a CSV input.')
    files = task_files(row)
    if slot not in files:
        raise HTTPException(404, 'Input not uploaded.')
    import csv
    with open(files[slot], encoding='utf-8-sig', errors='replace', newline='') as handle:
        rows = list(__import__('itertools').islice(csv.reader(handle), 11))
    return {'columns': rows[0] if rows else [], 'rows': rows[1:], 'note': 'First 10 rows; raw input values.'}

@app.get('/api/runs/{rid}/table')
def result_table(rid: str, path: str, offset: int = 0, q: str = '', user=Depends(current_user)):
    own_run(rid, user)
    folder = run_path(rid).resolve()
    target = (folder / path).resolve()
    if folder not in target.parents or target.suffix.lower() not in ('.csv', '.tsv') or not target.is_file():
        raise HTTPException(404, 'Result table not found.')
    if 'tables' not in target.relative_to(folder).parts:
        raise HTTPException(422, 'Choose a table output.')
    import csv
    offset = max(0, min(offset, 10000000))
    selected, total = [], 0
    with target.open(encoding='utf-8-sig', errors='replace', newline='') as handle:
        reader = csv.reader(handle, delimiter='\t' if target.suffix == '.tsv' else ',')
        columns = next(reader, [])
        for row in reader:
            if q and q[:200].lower() not in ' '.join(row).lower():
                continue
            if offset <= total < offset + 50:
                selected.append(row)
            total += 1
    return {'columns': columns, 'rows': selected, 'total': total, 'offset': offset, 'limit': 50}

@app.get('/api/runs/{rid}/report/view',response_class=HTMLResponse)
def view_report(rid: str,version: str|None=None,user=Depends(current_user)):
    own_run(rid,user)
    folder=run_path(rid);report_root=folder
    if not version:
        latest_version=query('SELECT id FROM report_versions WHERE run_id=? ORDER BY created DESC LIMIT 1',(rid,),one=True)
        if latest_version:version=latest_version['id']
    if version:
        if not query('SELECT id FROM report_versions WHERE id=? AND run_id=?',(version,rid),one=True):raise HTTPException(404,'Report version not found.')
        report_root=folder/'report_versions'/version
    file=__import__('backend.fs_paths',fromlist=['io_path']).io_path(report_root/'report.html')
    if not file.is_file():raise HTTPException(404,'Factual report is not ready.')
    import html
    from urllib.parse import quote
    page=file.read_text(encoding='utf-8')
    def source(match):
        path=html.unescape(match.group(1))
        return 'href="/api/runs/'+rid+'/evidence?path='+quote(path,safe='')+'"'
    page=re.sub(r'href="([^"#]+)"',source,page)
    page=re.sub(r'src="previews/([^"]+)"',lambda m:'src="/api/runs/'+rid+'/preview?name='+quote(html.unescape(m.group(1)),safe='')+('&version='+version if version else '')+'"',page)
    return HTMLResponse(page)


@app.get('/api/runs/{rid}/evidence',response_class=HTMLResponse)
def view_evidence(rid: str,path: str,user=Depends(current_user)):
    own_run(rid,user)
    folder=run_path(rid).resolve();target=(folder/path).resolve()
    if folder not in target.parents or not target.is_file() or target.suffix.lower() not in ('.csv','.tsv','.json','.jsonl','.log'):raise HTTPException(404,'Evidence not found.')
    if target.parent==folder/'inputs':raise HTTPException(404,'Choose exported evidence, not raw input.')
    import html
    e=lambda x:html.escape(str(x))
    if target.suffix.lower() in ('.csv','.tsv'):
        data=result_table(rid,path,0,'',user)
        body='<p>First '+str(len(data['rows']))+' of '+str(data['total'])+' rows. Full table available in Results.</p><div style="overflow:auto"><table><tr>'+''.join('<th>'+e(c)+'</th>' for c in data['columns'])+'</tr>'+''.join('<tr>'+''.join('<td>'+e(v)+'</td>' for v in r)+'</tr>' for r in data['rows'])+'</table></div>'
    else:
        with target.open(encoding='utf-8',errors='replace') as f:body='<pre>'+e(f.read(100000))+'</pre><p>Preview limited to 100,000 characters.</p>'
    return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Run evidence</title><style>body{font:14px/1.6 system-ui;padding:24px}td,th{padding:8px;border:1px solid #ddd}pre{white-space:pre-wrap}</style><h1>'+e(path)+'</h1><p>Run '+e(rid)+'</p>'+body)


@app.get('/api/resources/{name}')
def resource(name: str):
    paths = {'site-guide': ROOT/'docs/SITE_EXPLORER.zh-CN.md', 'user-guide': ROOT/'docs/QUICKSTART.zh-CN.md', 'developer-guide': ROOT/'docs/DEVELOPER.md',
             'api-setup': ROOT/'docs/API_SETUP.zh-CN.md', 'P2.py': PIPELINES['P2'], 'G2.py': PIPELINES['G2']}
    if name not in paths or not paths[name].is_file():
        raise HTTPException(404, 'Resource not found.')
    return FileResponse(paths[name], filename=paths[name].name)


@app.get('/api/model/config')
def model_configuration(user=Depends(current_user)):
    return configuration_status()


@app.post('/api/model/config/reload')
def reload_model_configuration(user=Depends(current_user)):
    with LOCK:
        if CHAT_TASKS:
            raise HTTPException(409,'Wait for active chat requests to finish before reloading model configuration.')
        slots=0
        try:
            for _ in range(2):
                if not assistant.MODEL_SLOTS.acquire(blocking=False):
                    raise HTTPException(409,'Wait for active model requests to finish before reloading configuration.')
                slots+=1
            load_local_settings()
            return configuration_status()
        finally:
            for _ in range(slots): assistant.MODEL_SLOTS.release()


@app.post('/api/model/test')
def model_test(user=Depends(current_user)):
    status=configuration_status()
    if not status['ready']:
        raise HTTPException(422,'Model configuration incomplete. '+' '.join(status['issues'])+' Open Learn → Model configuration for details.')
    try: return assistant.test_connection()
    except Exception as exc: raise HTTPException(502, str(exc)[:300]) from None


@app.get('/api/tasks/{tid}/compare')
def compare_runs(tid: str, left: str, right: str, user=Depends(current_user)):
    own_task(tid,user)
    results=[]
    for rid in (left,right):
        row=own_run(rid,user)
        if row['task_id']!=tid: raise HTTPException(404,'Run not found in this task.')
        record=get_run(rid,user)
        results.append({k:record.get(k) for k in ('id','status','frozen_config','summary','input_sha256','platform_version')})
    a,b=results
    diffs=[{'field':k,'left':(a['frozen_config'] or {}).get(k),'right':(b['frozen_config'] or {}).get(k)}
           for k in sorted(set(a['frozen_config'] or {})|set(b['frozen_config'] or {}))
           if (a['frozen_config'] or {}).get(k)!=(b['frozen_config'] or {}).get(k)]
    return {'left':a,'right':b,'configuration_differences':diffs,'same_inputs':bool(a['input_sha256']) and a['input_sha256']==b['input_sha256'],
            'result_comparison':__import__('backend.comparison',fromlist=['compare_results']).compare_results(run_path(left),run_path(right)),
            'scope':'Frozen configurations, recorded routes, QC counts and compatible exported result sets. Different inputs cannot be equated by run-local IDs.'}


class ReportLanguage(BaseModel):
    language: str=Field(default='en',pattern='^(en|zh)$')


@app.post('/api/runs/{rid}/interpretation')
def report_interpretation(rid: str,body:ReportLanguage|None=None,user=Depends(current_user)):
    row=own_run(rid,user)
    if row['analysis_status']!='succeeded' or row['status'] in ACTIVE:raise HTTPException(409,'Complete analysis first.')
    try:return public_report_job(REPORTS.enqueue(rid,'interpretation',user['id'],language=body.language if body else None))
    except ValueError as exc:raise HTTPException(429,str(exc)) from None


@app.post('/api/runs/{rid}/replot')
def replot(rid: str, user=Depends(current_user)):
    row=own_run(rid,user)
    if row['analysis_status']!='succeeded' or row['status'] in ACTIVE:
        raise HTTPException(409,'Redraw requires completed analysis outputs.')
    return {'status':enqueue_figures(rid),'note':'Queued independently from analysis; frozen tables and original figures are retained.'}


@app.get('/api/runs/{rid}/replot')
def replot_status(rid: str, user=Depends(current_user)):
    own_run(rid,user)
    return query('SELECT status,error FROM figure_jobs WHERE run_id=?',(rid,),one=True) or {'status':'not_started','error':None}


class IntakeMessage(BaseModel):
    text: str = Field(min_length=1,max_length=4000)


def close_intake(user_id, task_id=None):
    """Called under LOCK. Archive this account's active draft and clear all model context."""
    scope='intake:'+user_id
    if scope in CHAT_TASKS:raise HTTPException(409,'Wait for the current experiment discussion to finish.')
    with connect() as db:
        messages=[dict(x) for x in db.execute('SELECT * FROM intake_messages WHERE user_id=? ORDER BY id',(user_id,))]
        turns=[dict(x) for x in db.execute('SELECT * FROM intake_turns WHERE user_id=? ORDER BY id',(user_id,))]
        state=db.execute('SELECT * FROM experiment_states WHERE scope=?',(scope,)).fetchone()
        if messages or turns or state:
            payload={'messages':messages,'provider_turns':turns,'state':dict(state) if state else None}
            db.execute('INSERT INTO intake_archives VALUES(?,?,?,?,?)',(uuid.uuid4().hex,user_id,task_id,now(),json.dumps(payload,ensure_ascii=False)))
        db.execute('DELETE FROM intake_messages WHERE user_id=?',(user_id,))
        db.execute('DELETE FROM intake_turns WHERE user_id=?',(user_id,))
        db.execute('DELETE FROM experiment_states WHERE scope=?',(scope,))


@app.post('/api/intake/reset')
def reset_intake(user=Depends(current_user)):
    with LOCK:close_intake(user['id'])
    return {'ok':True,'note':'New experiment discussion. Previous draft archived; existing tasks unchanged.'}


@app.get('/api/intake')
def intake_history(user=Depends(current_user)):
    return query('SELECT id,role,content,created FROM intake_messages WHERE user_id=? ORDER BY id',(user['id'],))


@app.post('/api/intake')
def intake(body: IntakeMessage, user=Depends(current_user)):
    token='intake:'+user['id']
    with LOCK:
        if token in CHAT_TASKS: raise HTTPException(409,'An intake reply is already active.')
        CHAT_TASKS.add(token)
    try: return _intake_impl(body,user)
    finally:
        with LOCK: CHAT_TASKS.discard(token)


def _intake_impl(body,user):
    text=body.text.strip()
    if not text:raise HTTPException(422,'Describe your experiment first.')
    scope='intake:'+user['id']
    def provider(state):
        assessment=state['assessment']
        fallback=('Suggested branch: '+(assessment['recommendation'] or 'more design information needed')+'\n\n'+'\n'.join(assessment['reasons']+assessment['issues']+assessment['questions'])+
                  '\n\nChoose and confirm a branch below, then upload files inside the task. No task or analysis has started. Local rules guidance.')
        if not assistant.available():return fallback,[]
        key=assistant.provider_key()
        turns=query('SELECT messages FROM intake_turns WHERE user_id=? AND provider_key=? ORDER BY id DESC LIMIT 4',(user['id'],key))[::-1]
        history=[(v if isinstance(v,dict) else {'_chat_messages':v}) for t in turns for v in [json.loads(t['messages'])]]
        context={**state['context'],'file_requirements':file_requirements(),'stage':'intake','response_language':'Chinese' if re.search(r'[\u4e00-\u9fff]',text) else 'English','note':'Do not ask for uploads on this page. Recommend P2/G2 from design_assessment. Ask focused missing-information questions. User explicitly selects branch and confirms. No task has been created; no analysis has run.'}
        try:answer,trace=assistant.respond(history,text,context)
        except Exception as exc:
            return fallback+'\nModel temporarily unavailable: '+str(exc)[:240],['model_unavailable']
        if context.get('_provider_turn'):write('INSERT INTO intake_turns(user_id,provider_key,messages,created) VALUES(?,?,?,?)',(user['id'],key,json.dumps(context['_provider_turn']),now()))
        return 'Model experiment guide · '+os.environ['OPENAI_MODEL']+'\n\n'+answer,trace
    state=agent.run_turn(text,experiment_state(scope)['design'],{'stage':'intake'},provider)
    with LOCK:
        save_experiment(scope,user['id'],state['design'],state['trace'],'needs_information')
        for role,content in [('user',text),('assistant',state['answer'])]:write('INSERT INTO intake_messages(user_id,role,content,created) VALUES(?,?,?,?)',(user['id'],role,content,now()))
    return intake_history(user)


@app.post('/api/runs/{rid}/copy-configuration')
def copy_configuration(rid: str,user=Depends(current_user)):
    with LOCK:
        source=own_run(rid,user);row=own_task(source['task_id'],user)
        if query("SELECT id FROM runs WHERE task_id=? AND status IN ('queued','running','cancelling')",(row['id'],)):raise HTTPException(409,'Wait for the active analysis before replacing the draft.')
        manifest=json.loads((run_path(rid)/'manifest.json').read_text(encoding='utf-8'))
        frozen=AnalysisConfig(**{**json.loads(row['config']),**manifest['config']})
        write('UPDATE tasks SET config=? WHERE id=?',(json.dumps(branch_config(row['branch'],frozen)),row['id']))
        if manifest.get('design'):save_experiment(row['id'],user['id'],manifest['design'])
        write('DELETE FROM run_reviews WHERE task_id=?',(row['id'],))
    return {'status':'copied_to_saved_draft','task_id':row['id'],'source_run':rid,'note':'Inputs are not replaced. Review current files and settings before creating a new run.'}


@app.post('/api/maintenance/backup')
def manual_backup(user=Depends(current_user)):
    with LOCK:path=migrations.backup_database(DB)
    return {'filename':path.name,'scope':'SQLite accounts/tasks/configuration/history only. Copy the full data directory while stopped to back up scientific files.'}


DIST = ROOT / 'frontend' / 'dist'
if DIST.is_dir():
    app.mount('/', StaticFiles(directory=DIST, html=True), name='frontend')
