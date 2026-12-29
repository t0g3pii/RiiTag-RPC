import os
import platform
import sys
import webbrowser

CACHE_DIR_NAME = 'riitag-rpc'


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
    if not (platform.system() == 'Linux' and hasattr(sys, '_MEIPASS')):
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
