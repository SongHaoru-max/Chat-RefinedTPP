"""Load operator settings, retaining explicit process-environment precedence."""
import os
from pathlib import Path
import re
import threading

ROOT = Path(__file__).resolve().parents[1]
KEYS = {'NCBI_EMAIL','NCBI_API_KEY','REFINEDTPP_ONLINE_LOOKUPS','RSCRIPT','OPENAI_API_KEY','OPENAI_MODEL','OPENAI_BASE_URL','REFINEDTPP_ENABLE_LLM',
        'REFINEDTPP_MODEL_PROTOCOL','REFINEDTPP_THINKING','REFINEDTPP_REASONING_EFFORT',
        'REFINEDTPP_FACT_REPORT_TIMEOUT','REFINEDTPP_MODEL_REPORT_TIMEOUT','REFINEDTPP_DATA_DIR','REFINEDTPP_RUN_TIMEOUT'}
_LOCK = threading.RLock()
# Values set by this loader may be refreshed. Values supplied by the launcher/shell win.
_LOADED = {}
_ERROR = None


def _values(file):
    values = {}
    for raw in file.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if line.startswith('export '): line = line[7:].lstrip()
        if not line or line.startswith('#') or '=' not in line: continue
        key,value = line.split('=',1);key=key.strip();value=value.strip()
        if key not in KEYS: continue
        if value.startswith(('"',"'")):
            quote=value[0];end=value.find(quote,1)
            if end<0: raise ValueError('Unclosed quoted configuration value.')
            value=value[1:end]
        else:
            value=re.split(r'\s+#',value,maxsplit=1)[0].strip()
        values[key]=value
    return values


def load_local_settings():
    global _ERROR
    with _LOCK:
        file=ROOT/'.env'
        try:
            values=_values(file) if file.is_file() else {}
            _ERROR=None
        except (OSError,UnicodeError,ValueError):
            # Never return a line/value: it may contain the API key.
            _ERROR='Cannot read .env. Save it as UTF-8 and check matching quotes.'
            return
        for key,old in list(_LOADED.items()):
            if key not in values and os.environ.get(key)==old:
                os.environ.pop(key,None);_LOADED.pop(key,None)
        for key,value in values.items():
            if key not in os.environ or (key in _LOADED and os.environ[key]==_LOADED[key]):
                os.environ[key]=value;_LOADED[key]=value


def configuration_status():
    with _LOCK:
        file=ROOT/'.env'
        try: values=_values(file) if file.is_file() else {}
        except (OSError,UnicodeError,ValueError): values={}
        fields={key:bool(os.environ.get(key,'').strip()) for key in ('OPENAI_API_KEY','OPENAI_MODEL')}
        enabled=os.environ.get('REFINEDTPP_ENABLE_LLM','').strip()=='1'
        issues=[]
        if _ERROR: issues.append(_ERROR)
        if not enabled: issues.append('REFINEDTPP_ENABLE_LLM must be 1.')
        issues.extend(f'{key} is missing or empty.' for key,present in fields.items() if not present)
        conflicts=sorted(key for key,value in values.items() if key not in _LOADED and os.environ.get(key)!=value)
        if conflicts: issues.append('Process environment overrides .env for: '+', '.join(conflicts)+'. Restart after checking launcher/system environment.')
        if not file.is_file() and (ROOT/'.env.txt').is_file():
            issues.append('Found .env.txt. Enable file extensions and rename it to .env.')
        if not file.is_file() and not (enabled and all(fields.values())):
            issues.append('No .env found next to start.bat. Copy .env.example to .env in this directory.')
        return {'ready':enabled and all(fields.values()) and not _ERROR,'env_path':str(file),
                'env_file_exists':file.is_file(),'env_txt_exists':(ROOT/'.env.txt').is_file(),
                'enabled':enabled,'fields_present':fields,'environment_overrides':conflicts,'issues':issues,
                'note':'API key values are never returned. Save .env, then use Reload configuration. Existing chats may need reopening to refresh their mode.'}
