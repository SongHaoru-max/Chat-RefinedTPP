"""Keep one API owner per data directory, including across different ports."""
from contextlib import contextmanager
import os

@contextmanager
def installation_lock(directory):
    path=directory/'platform.lock'
    with path.open('a+b') as handle:
        if handle.tell()==0: handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except (OSError,BlockingIOError):
            raise RuntimeError('This data directory is already open in another server. Stop that server before starting another copy.') from None
        try: yield
        finally:
            handle.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_UN)
