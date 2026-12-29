"""Decides whether the app starts with a window or in the background."""
import os
import sys

from . import instance
from .console import allow_show, ensure_console
from .preferences import Preferences
from .util import get_cache, is_bundled, spawn

# The user already waited once when the app is just reopened
skip_splash = False


def is_background():
    """Prepares the start, returns True if the app should run in the background."""
    if '--background' in sys.argv:
        return True

    if '--quit' in sys.argv:
        instance.stop_background()
        sys.exit(0)

    allow_show()
    if instance.send('show') == 'window':
        print('RiiTag-RPC is already open.')
        sys.exit(0)

    # Opening the app a second time always shows the window
    was_running = instance.stop_background()

    if not was_running and '--window' not in sys.argv and _starts_in_background():
        if sys.platform == 'win32' and is_bundled():
            return True

        spawn('--background')
        print('RiiTag-RPC is now running in the background.\n'
              'Start it again to open it.')
        sys.exit(0)

    global skip_splash
    skip_splash = was_running or '--window' in sys.argv

    ensure_console()
    return False


def _starts_in_background():
    if not os.path.isfile(get_cache('token.json')):
        return False

    try:
        return Preferences.load(get_cache('prefs.json')).start_in_background
    except (OSError, ValueError):
        return False
