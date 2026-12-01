"""Time and memory limits for worker processes.

These stop runaway schemas. They are NOT a security sandbox: generated code still
runs with the permissions of the user who started the gate.
"""

import json
import subprocess
import sys

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _Extended(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _Basic), ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    def _limit_memory(process, limit):
        job = _kernel.CreateJobObjectW(None, None)
        info = _Extended()
        # PROCESS_MEMORY | KILL_ON_JOB_CLOSE
        info.BasicLimitInformation.LimitFlags = 0x100 | 0x2000
        info.ProcessMemoryLimit = limit
        ok = job and _kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        ok = ok and _kernel.AssignProcessToJobObject(job, int(process._handle))
        if not ok:
            raise OSError(ctypes.get_last_error(), "could not apply the memory limit")
        return lambda: _kernel.CloseHandle(job)

    def _preexec(limit):
        return None

else:
    import resource

    def _limit_memory(process, limit):
        return lambda: None

    def _preexec(limit):
        return lambda: resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def run_worker(script: str, job: dict, time_limit: float, memory_limit: int):
    """Return (result, failure). `failure` describes a limit or crash caused by the schema."""
    process = subprocess.Popen(
        [sys.executable, "-I", "-X", "utf8", script],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        preexec_fn=_preexec(memory_limit),
    )
    try:
        release = _limit_memory(process, memory_limit)
    except OSError:
        process.kill()
        process.communicate()
        raise
    try:
        # The worker waits for this line, so the limit is in place before any schema code runs.
        out, err = process.communicate((json.dumps(job) + "\n").encode("utf-8"), timeout=time_limit)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        return None, f"did not finish within {time_limit:g}s"
    finally:
        release()
    if process.returncode != 0 or not out:
        text = err.decode("utf-8", "replace")
        if "MemoryError" in text:
            return None, f"ran out of memory: exceeded the limit of {memory_limit // (1024 * 1024)} MB"
        lines = [line for line in text.strip().splitlines() if line.strip()]
        tail = lines[-1][:300] if lines else ""
        return None, f"worker died (exit {process.returncode}), possibly the memory limit. {tail}".strip()
    return json.loads(out.decode("utf-8")), None
