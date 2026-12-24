"""Parent-lifetime child cleanup. Windows Job Object; Linux parent-death signal."""
import os
import threading

_JOB=None
_LOCK=threading.Lock()

def attach_child(proc):
    if os.name!='nt' or proc.poll() is not None:return
    import ctypes
    from ctypes import wintypes as w
    global _JOB
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    class Basic(ctypes.Structure):
        _fields_=[('PerProcessUserTimeLimit',ctypes.c_int64),('PerJobUserTimeLimit',ctypes.c_int64),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
    class Counters(ctypes.Structure):
        _fields_=[(n,ctypes.c_uint64) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
    class Extended(ctypes.Structure):
        _fields_=[('BasicLimitInformation',Basic),('IoInfo',Counters),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
    kernel.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];kernel.CreateJobObjectW.restype=w.HANDLE
    kernel.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];kernel.SetInformationJobObject.restype=w.BOOL
    kernel.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];kernel.AssignProcessToJobObject.restype=w.BOOL
    kernel.CloseHandle.argtypes=[w.HANDLE]
    with _LOCK:
        if _JOB is None:
            handle=kernel.CreateJobObjectW(None,None)
            if not handle:raise OSError(ctypes.get_last_error(),'Cannot create child-process cleanup job.')
            limits=Extended();limits.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)):
                kernel.CloseHandle(handle);raise OSError(ctypes.get_last_error(),'Cannot configure child-process cleanup job.')
            _JOB=handle
        if not kernel.AssignProcessToJobObject(_JOB,w.HANDLE(int(proc._handle))):
            if proc.poll() is None:
                proc.kill();proc.wait();raise OSError(ctypes.get_last_error(),'Cannot attach local worker to the cleanup job.')


def child_lifetime_guard():
    parent=os.environ.get('REFINEDTPP_PARENT_PID')
    if not parent:return
    if os.name=='posix' and __import__('sys').platform.startswith('linux'):
        import ctypes,signal
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.prctl(1,signal.SIGTERM,0,0,0)!=0:raise OSError(ctypes.get_errno(),'Cannot install parent-death signal.')
        if os.getppid()!=int(parent):raise SystemExit('Parent service has stopped; worker will not execute.')
