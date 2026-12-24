"""Native Windows long paths for Python/Pillow IO; never mutates OS settings."""
import os
from pathlib import Path

def io_path(path):
    value=os.path.abspath(os.fspath(path))
    if os.name=='nt' and not value.startswith('\\\\?\\'):
        value='\\\\?\\UNC\\'+value[2:] if value.startswith('\\\\') else '\\\\?\\'+value
    return Path(value)

def path_advice(root):
    size=len(str(Path(root).resolve()))
    return {'root_characters':size,'warning':('Deep installation path. Prefer a short data directory such as D:\\RefinedTPP-data; report IO uses Windows long paths.' if os.name=='nt' and size>100 else None)}
