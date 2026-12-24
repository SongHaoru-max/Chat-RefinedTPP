"""Versioned, transactional app-schema migrations with SQLite-consistent backups."""
import json
from pathlib import Path
import sqlite3
import time

SCHEMA_VERSION=1
SQL='''
CREATE TABLE IF NOT EXISTS task_memory(task_id TEXT PRIMARY KEY REFERENCES tasks(id),user_id TEXT NOT NULL,summary TEXT NOT NULL,updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS report_versions(id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),kind TEXT NOT NULL,created REAL NOT NULL,metadata TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tool_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT,user_id TEXT,run_id TEXT,tool TEXT NOT NULL,status TEXT NOT NULL,duration REAL NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied REAL NOT NULL,backup TEXT);
'''

def backup_database(path,destination=None):
    path=Path(path)
    target=Path(destination) if destination else path.parent/'backups'/('platform-'+time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns())[-6:]+'.sqlite3')
    target.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(path) as src,sqlite3.connect(target) as dest:
        src.backup(dest)
        if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Database backup integrity check failed.')
    return target

def check_version(path):
    path=Path(path)
    if not path.exists():return 0
    with sqlite3.connect(path) as db:
        version=db.execute('PRAGMA user_version').fetchone()[0]
    if version>SCHEMA_VERSION:raise RuntimeError('This database was created by a newer platform. Use its matching version; no migration was attempted.')
    return version

def migrate(path,backup=None):
    path=Path(path);version=check_version(path)
    if version==SCHEMA_VERSION:return
    backup=Path(backup) if backup else backup_database(path)
    with sqlite3.connect(path) as db:
        try:
            db.executescript('BEGIN IMMEDIATE;\n'+SQL)
            for table in ('provider_turns','messages'):
                if 'context_run_id' not in {r[1] for r in db.execute('PRAGMA table_info('+table+')')}:
                    db.execute('ALTER TABLE '+table+' ADD COLUMN context_run_id TEXT')
            if 'run_id' not in {r[1] for r in db.execute('PRAGMA table_info(run_reviews)')}:db.execute('ALTER TABLE run_reviews ADD COLUMN run_id TEXT')
            db.execute('INSERT INTO schema_migrations(version,applied,backup) VALUES(?,?,?)',(SCHEMA_VERSION,time.time(),backup.name))
            db.execute('PRAGMA user_version='+str(SCHEMA_VERSION));db.commit()
        except Exception:
            db.rollback();raise
