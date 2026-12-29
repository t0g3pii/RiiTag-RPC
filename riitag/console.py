"""Handles the console window of the app."""
import os
import signal
import sys

_close_handler = None  # must not be garbage collected


def ensure_console():
    """Opens a console window if there is none.

    The Windows version is built without a console, so that no window shows up
    when it starts in the background.
    """
    if sys.platform != 'win32':
        return

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
    )
    kernel32.SetStdHandle.argtypes = (wintypes.DWORD, wintypes.HANDLE)

    if kernel32.GetConsoleCP():  # there already is a console
        return

    if not kernel32.AllocConsole():
        raise ctypes.WinError(ctypes.get_last_error())

    def open_console(name):
        read_write, share, open_existing = 0xC0000000, 3, 3
        return kernel32.CreateFileW(name, read_write, share, None, open_existing, 0, None)

    kernel32.SetStdHandle(wintypes.DWORD(-10), open_console('CONIN$'))
    kernel32.SetStdHandle(wintypes.DWORD(-11), open_console('CONOUT$'))
    kernel32.SetStdHandle(wintypes.DWORD(-12), open_console('CONOUT$'))

    sys.stdin = sys.__stdin__ = open('CONIN$', encoding='utf-8')
    sys.stdout = sys.__stdout__ = open('CONOUT$', 'w', encoding='utf-8')
    sys.stderr = sys.__stderr__ = open('CONOUT$', 'w', encoding='utf-8')


def on_close(callback):
    """Calls the callback when the user closes the window (not on a normal exit)."""
    global _close_handler

    if sys.platform != 'win32':
        def handle_hangup(*_):
            callback()
            os._exit(0)

        signal.signal(signal.SIGHUP, handle_hangup)
        return

    import ctypes
    from ctypes import wintypes

    ctrl_close_event = 2

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    def handle_event(event):
        if event == ctrl_close_event:
            callback()
        return False  # let Windows end the process

    _close_handler = handle_event
    ctypes.windll.kernel32.SetConsoleCtrlHandler(handle_event, True)
