"""Runs RiiTag-RPC without a window."""
import json
import logging
import logging.handlers
import signal
import sys
import threading
import time

import requests

from . import autostart, instance, oauth2, presence, watcher
from .preferences import Preferences
from .user import RiitagInfo
from .util import get_cache, open_url, resource_path, spawn

log = logging.getLogger('riitag')

RETRY_AFTER = 30
OPEN_COOLDOWN = 10


class BackgroundApp:
    def __init__(self, config):
        self._config = config
        self._preferences = Preferences.load(get_cache('prefs.json'))
        self._rpc_handler = presence.RPCHandler(config.get('rpc', {}).get('client_id'))

        self._user = None
        self._status = 'Starting...'
        self._stopped = threading.Event()
        self._icon = None
        self._opened_at = None
        self._server = instance.InstanceServer('background', on_quit=self.stop)

    def run(self):
        self._setup_logging()

        if running := instance.send('ping'):
            log.info('RiiTag-RPC is already running (%s)', running)
            return

        log.info('Started')
        self._server.start()
        autostart.update_path()

        threading.Thread(target=self._work, daemon=True).start()
        try:
            if sys.platform == 'win32':
                self._run_tray()
            else:
                signal.signal(signal.SIGTERM, lambda *_: self.stop())
                self._stopped.wait()
        finally:
            self._stopped.set()
            self._server.close()
            log.info('Stopped')

    def stop(self):
        self._stopped.set()
        if self._icon:
            self._icon.stop()

    @staticmethod
    def _setup_logging():
        handler = logging.handlers.RotatingFileHandler(
            get_cache('background.log'), maxBytes=200_000, backupCount=1, encoding='utf-8'
        )
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.INFO)

    ########
    # Tray #
    ########

    def _run_tray(self):
        import pystray
        from PIL import Image

        self._icon = pystray.Icon(
            'RiiTag-RPC',
            icon=Image.open(resource_path('icon.ico')),
            title='RiiTag-RPC',
            menu=pystray.Menu(
                pystray.MenuItem(lambda _: self._status, None, enabled=False),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('Open', self._open_window, default=True),
                pystray.MenuItem('View RiiTag', self._view_riitag, enabled=lambda _: self._user is not None),
                pystray.MenuItem('Exit', self.stop)
            )
        )
        if not self._stopped.is_set():
            self._icon.run()

    def _set_status(self, status):
        if status == self._status:
            return

        log.info(status)
        self._status = status
        if self._icon:
            self._icon.title = f'RiiTag-RPC - {status}'[:127]  # limit of Windows
            self._icon.update_menu()

    def _open_window(self):
        # A double click arrives as two clicks
        now = time.monotonic()
        if self._opened_at is not None and now - self._opened_at < OPEN_COOLDOWN:
            return
        self._opened_at = now

        # The new window will tell us to quit
        spawn('--window')

    def _view_riitag(self):
        open_url(f'https://riitag.t0g3pii.de/user/{self._user.id}')

    ##########
    # Worker #
    ##########

    def _work(self):
        try:
            while not self._login():
                if self._stopped.wait(RETRY_AFTER):
                    return
        except (KeyError, TypeError, ValueError, OSError) as error:
            # Never logged in, logged out or revoked
            log.warning('Login required: %r', error)
            if sys.platform == 'win32':
                spawn('--window')
            self.stop()
            return

        self._set_status('No game')
        while not self._stopped.is_set():
            riitag_watcher = watcher.RiitagWatcher(
                preferences=self._preferences,
                user=self._user,
                update_callback=self._update_riitag,
                message_callback=lambda title, message: self._set_status(title)
            )
            riitag_watcher.start()
            while riitag_watcher.is_alive() and not self._stopped.wait(1):
                pass

            riitag_watcher.stop()
            if self._stopped.wait(RETRY_AFTER):  # only continues after a crash
                return

    def _login(self):
        """Returns False if there is no connection to Discord right now."""
        with open(get_cache('token.json')) as file:
            token_data = json.load(file)

        token = oauth2.OAuth2Token(oauth2.OAuth2Client(self._config.get('oauth2')), **token_data)
        try:
            if token.needs_refresh:
                token.refresh()
                token.save(get_cache('token.json'))

            self._user = token.get_user()
        except requests.HTTPError as error:
            if error.response.status_code in (400, 401, 403):
                raise ValueError('Discord rejected the login') from error
            self._set_status('Waiting for Discord...')
            return False
        except requests.RequestException:
            self._set_status('No internet connection')
            return False

        return True

    def _update_riitag(self, riitag: RiitagInfo):
        if not riitag:
            return

        try:
            title = self._rpc_handler.show_riitag(riitag)
        except presence.PyPresenceException:
            self._set_status('Discord is not running')
            raise

        self._set_status(title.name if title else 'No game')
