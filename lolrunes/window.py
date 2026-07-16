from __future__ import annotations

import os


SW_HIDE = 0
SW_MINIMIZE = 6
SW_RESTORE = 9


def minimize_console() -> None:
    show_console(SW_MINIMIZE)


def hide_console() -> None:
    show_console(SW_HIDE)


def restore_console() -> None:
    if os.name != "nt":
        return
    import ctypes

    hwnd = console_window()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, SW_RESTORE)
        ctypes.windll.user32.SetForegroundWindow(hwnd)


def show_console(command: int) -> None:
    if os.name != "nt":
        return
    import ctypes

    hwnd = console_window()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, command)


def console_window() -> int:
    if os.name != "nt":
        return 0
    import ctypes

    return int(ctypes.windll.kernel32.GetConsoleWindow())
