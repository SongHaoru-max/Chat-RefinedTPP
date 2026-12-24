"""Consistent DB-only backup. Stop the app and copy data for a full scientific backup."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.settings import load_local_settings,ROOT
load_local_settings()
import os
from backend.migrations import backup_database
if __name__=='__main__':
    data=Path(os.environ.get('REFINEDTPP_DATA_DIR',ROOT/'data')).resolve()
    path=data/'platform.sqlite3'
    if not path.is_file():raise SystemExit('No local database exists yet.')
    print('Database backup: '+str(backup_database(path)))
    print('This excludes uploaded data and result files. Stop the service and copy the entire data folder for a full backup.')
