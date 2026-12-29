"""Handles the console window of the app."""
import sys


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


def allow_show():
    """Lets the running instance bring its window to the front."""
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # any process


def show():
    """Brings the window to the front (only possible on Windows)."""
    if sys.platform != 'win32':
        return

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    get_window = ctypes.windll.kernel32.GetConsoleWindow
    get_window.restype = wintypes.HWND

    window = wintypes.HWND(get_window())
    if user32.IsIconic(window):
        user32.ShowWindow(window, 9)  # SW_RESTORE
    user32.SetForegroundWindow(window)



def enable_escape_codes():
    if sys.platform == 'win32':
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        # ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING
        kernel32.SetConsoleMode(ctypes.c_void_p(kernel32.GetStdHandle(-11)), 0x0001 | 0x0004)
