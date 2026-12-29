"""Decides what this process is: the app itself or just a window for it."""
import os
import sys

from . import instance
from .console import allow_show
from .preferences import Preferences
from .util import get_cache, is_bundled, spawn


def prepare():
    """Only returns if this process should run the app itself."""
    if '--quit' in sys.argv:
        instance.request('quit')
        sys.exit(0)

    if '--background' in sys.argv or '--server' in sys.argv:
        if instance.request('ping'):  # already running
            sys.exit(0)
        return

    allow_show()
    state = instance.request('show')
    if state == 'window':
        print('RiiTag-RPC is already open.')
        sys.exit(0)

    if not state and '--window' not in sys.argv and _starts_in_background():
        if sys.platform == 'win32' and is_bundled():
            sys.argv.append('--background')
            return

        spawn('--background')
        print('RiiTag-RPC is now running in the background.\nStart it again to open it.')
        sys.exit(0)

    from . import window
    window.run()
    sys.exit(0)


def _starts_in_background():
    if not os.path.isfile(get_cache('token.json')):
        return False

    try:
        return Preferences.load(get_cache('prefs.json')).start_in_background
    except (OSError, ValueError):
        return False
