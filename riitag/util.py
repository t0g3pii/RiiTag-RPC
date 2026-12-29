import os
import platform
import subprocess
import sys
import webbrowser

CACHE_DIR_NAME = 'riitag-rpc'
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def is_bundled():
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')


# noinspection PyProtectedMember,PyUnresolvedReferences
def resource_path(relative_path):
    """Path of a bundled file, no matter where the app was started from."""
    return os.path.join(sys._MEIPASS if is_bundled() else BASE_DIR, relative_path)


def get_cache_dir():
    plat = platform.system()
    if plat == 'Windows':
        path = os.getenv('LOCALAPPDATA')
    elif plat == 'Linux':
        fallback = os.path.join(os.getenv('HOME'), '.cache')
        path = os.getenv('XDG_CACHE_HOME', fallback)
    elif plat == 'Darwin':
        fallback = os.path.join(os.getenv('HOME'), 'Library/Caches')
        path = os.getenv('XDG_CACHE_HOME', fallback)
    else:
        raise OSError(f'Platform unsupported: {plat}')

    path = os.path.join(path, CACHE_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def get_cache(filename):
    return os.path.join(get_cache_dir(), filename)


def open_url(url):
    """Opens a URL in the default browser.

    The Linux binary points LD_LIBRARY_PATH to its bundled libraries. System
    programs like xdg-open must not inherit that, or they fail to start if
    they need newer versions of these libraries (e.g. OpenSSL on Fedora).
    """
    if not (platform.system() == 'Linux' and is_bundled()):
        return webbrowser.open(url)

    bundled_path = os.environ.pop('LD_LIBRARY_PATH', None)
    original_path = os.environ.get('LD_LIBRARY_PATH_ORIG')  # set by PyInstaller
    if original_path is not None:
        os.environ['LD_LIBRARY_PATH'] = original_path

    try:
        return webbrowser.open(url)
    finally:
        os.environ.pop('LD_LIBRARY_PATH', None)
        if bundled_path is not None:
            os.environ['LD_LIBRARY_PATH'] = bundled_path


def get_launch_command(*args):
    """The command which starts this app, for autostart and new processes."""
    if is_bundled():
        return [sys.executable, *args]

    python = sys.executable
    if sys.platform == 'win32' and '--window' not in args:
        # python.exe would open a console window
        pythonw = os.path.join(os.path.dirname(python), 'pythonw.exe')
        if os.path.isfile(pythonw):
            python = pythonw

    return [python, os.path.join(BASE_DIR, 'start.py'), *args]


def spawn(*args):
    """Starts this app again, independent of the current process."""
    env = os.environ.copy()
    if is_bundled():
        # Unpack again, our files are deleted as soon as we exit
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        original_path = env.pop('LD_LIBRARY_PATH_ORIG', None)
        env.pop('LD_LIBRARY_PATH', None)
        if original_path is not None:
            env['LD_LIBRARY_PATH'] = original_path

    options = {}
    if sys.platform == 'win32':
        # Only windows get a console
        options['creationflags'] = (
            subprocess.CREATE_NEW_CONSOLE if '--window' in args else subprocess.DETACHED_PROCESS
        )
    else:
        options['start_new_session'] = True

    return subprocess.Popen(
        get_launch_command(*args), env=env, cwd=os.path.expanduser('~'), close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options
    )
