"""One LOLRunes Auto at a time: a second start (the logon task and a manual launch) exits at once."""
from __future__ import annotations

import sys

MUTEX_NAME = "Local\LOLRunesAuto.SingleInstance"
_ERROR_ACCESS_DENIED = 5  # the running copy is elevated (the scheduled task) and this one is not
_ERROR_ALREADY_EXISTS = 183
_held: list[int] = []  # the handle lives as long as the process; Windows frees the mutex when it exits


def acquire(name: str = MUTEX_NAME) -> bool:
    """True when this is the only copy running (or on a system without named mutexes)."""
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    handle = kernel32.CreateMutexW(None, False, name)
    error = ctypes.get_last_error()
    if not handle:
        return error != _ERROR_ACCESS_DENIED
    if error == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _held.append(handle)
    return True
