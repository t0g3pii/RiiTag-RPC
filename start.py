import html
import json
import logging
import logging.handlers
import signal
import sys
import threading
import time
import uuid

from riitag import launch

# Has to happen first, a window doesn't need anything else
launch.prepare()

import nest_asyncio
import sentry_sdk
from prompt_toolkit.application import Application, DummyApplication, get_app
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.layout import Layout, DynamicContainer, FloatContainer, \
    Float, FormattedTextControl
from prompt_toolkit.layout.containers import HSplit, VSplit, Window, WindowAlign
from prompt_toolkit.widgets import Button
from prompt_toolkit.widgets import Frame

import menus
from riitag import autostart, instance, oauth2, terminal, user, watcher, presence, preferences
from riitag.util import get_cache, is_bundled, open_url, resource_path, spawn

nest_asyncio.apply()


log = logging.getLogger('riitag')


def on_error(exc_type, exc_value, exc_traceback):
    log.error('Unexpected error', exc_info=(exc_type, exc_value, exc_traceback))

    app: RiiTagApplication = get_app()
    if isinstance(app, DummyApplication):  # failed to start
        sys.exit(1)

    app.show_message(
        'Whoops!',
        'An unexpected error has occured.\n'
        'The exception will be reported so the developers can look into it.\n\n'
        'Need help? Contact us with this ID so we can help you out:\n' +
        (get_user_id() or '&lt;not found&gt;') + '\n\n' +
        'Reported exception:\n' +
        html.escape(f'{exc_type.__name__} - {exc_value or "<no except value>"}')
    )


def on_thread_error(args):
    on_error(args.exc_type, args.exc_value, args.exc_traceback)


sys.excepthook = on_error
threading.excepthook = on_thread_error

log_handler = logging.handlers.RotatingFileHandler(
    get_cache('riitag-rpc.log'), maxBytes=200_000, backupCount=1, encoding='utf-8'
)
log_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
log.addHandler(log_handler)
log.setLevel(logging.INFO)


def get_user_id():
    try:
        with open(get_cache('_uid'), 'r') as f:
            return f.read().strip()
    except FileNotFoundError:
        uid = str(uuid.uuid4())
        try:
            with open(get_cache('_uid'), 'w+') as f:
                f.write(uid)
        except:
            return None
        return uid


try:
    with open(resource_path('config.json'), 'r') as file:
        CONFIG: dict = json.load(file)
except FileNotFoundError:
    print('[!] The config file seems to be missing.')
    print('[!] Please re-download this program or create it manually.')

    input()
    sys.exit(1)

VERSION = CONFIG.get('version', '<unknown_version>')
sentry_sdk.init(
    "https://0206915cd7604929997a753583292296@o107347.ingest.sentry.io/5450405",
    traces_sample_rate=1.0,
    release=f'riitag-rpc@{VERSION}'
)
sentry_sdk.set_user({'id': get_user_id()})
sentry_sdk.set_tag('bundled', is_bundled())


START_TIMEOUT = 30
OPEN_COOLDOWN = 10


class RiiTagApplication(Application):
    def __init__(self, *args, **kwargs):
        self.token: oauth2.OAuth2Token | None = None
        self.user: user.User | None = None
        self.riitag_watcher: watcher.RiitagWatcher | None = None

        self.window: terminal.WindowConnection | None = None
        self._window_input = terminal.WindowInput()
        self._window_output = terminal.WindowOutput()
        self._opened_at = None

        self._status = None
        self._tray = None
        if sys.platform == 'win32':
            from riitag.tray import Tray
            self._tray = Tray(on_open=self.open_window, on_view=self.view_riitag, on_exit=self.quit)

        self._current_menu: menus.Menu | None = None
        self._float_message_layout = None

        self.preferences = preferences.Preferences.load(get_cache('prefs.json'))
        self.oauth_client = oauth2.OAuth2Client(CONFIG.get('oauth2'))
        self.rpc_handler = presence.RPCHandler(
            CONFIG.get('rpc', {}).get('client_id')
        )

        self.set_menu(menus.SplashScreen)

        super().__init__(*args, **kwargs,
                         layout=Layout(DynamicContainer(self._get_layout)),
                         full_screen=True,
                         input=self._window_input,
                         output=self._window_output)

        self.oauth_client.start_server(CONFIG.get('port', 4000))

    def run(self, in_background=False):
        """Runs until the user quits, no matter if there is a window."""
        server = instance.InstanceServer(self._on_command)

        def on_start():
            server.start()
            if self._tray:
                self._tray.start()
            else:
                signal.signal(signal.SIGTERM, lambda *_: self.quit())

            if in_background:
                self._current_menu.skip()
            else:
                self.loop.call_later(START_TIMEOUT, self._quit_without_window)

        log.info('Started')
        try:
            super().run(pre_run=on_start)
        finally:
            server.close()
            if self._tray:
                self._tray.stop()
            if self.window:
                self.window.close()
                self.window.wait_closed(timeout=2)
            log.info('Stopped')

    def quit(self):
        """Can be called from any thread."""
        log.info('Quit requested')
        self.loop.call_soon_threadsafe(self._current_menu.quit_app)

    def _quit_without_window(self):
        # Nobody would know that we are running
        if self._opened_at is None and not self.window:
            self.quit()

    def set_status(self, status):
        if status == self._status:
            return

        log.info(status)
        self._status = status
        if self._tray:
            self._tray.set_status(status)

    def view_riitag(self):
        if self.user:
            open_url(f'https://riitag.t0g3pii.de/user/{self.user.id}')

    ##########
    # Window #
    ##########

    def open_window(self):
        if self.window:
            self.window.send(show=True)
            return

        # A double click on the icon arrives as two clicks
        now = time.monotonic()
        if self._opened_at is None or now - self._opened_at >= OPEN_COOLDOWN:
            self._opened_at = now
            log.info('Opening window')
            spawn('--window')

    def hide_window(self):
        window = self.window
        if window:
            self._set_window(None)
            window.close('' if self._tray else
                         'RiiTag-RPC is now running in the background.\nStart it again to open it.')

    def _set_window(self, window):
        self.renderer.reset()  # leaves the full screen mode of the old window
        self.output.flush()

        self.window = self._window_output.window = window
        self._opened_at = None if window is None else self._opened_at or time.monotonic()
        log.info('Window opened' if window else 'Window closed')
        if window:
            self.output.set_title(self.version_string)
            self._redraw()

    def _on_command(self, connection, message):
        command = message['command']
        if command == 'attach':
            self._serve_window(terminal.WindowConnection(connection, message))
            return True

        instance.send_message(connection, state='window' if self.window else 'background')
        if command == 'quit':
            self.quit()
        elif command == 'show' and self.window:
            self.window.send(show=True)

    def _serve_window(self, window):
        def attach():
            if self.window:  # two were opened at the same time
                window.close('RiiTag-RPC is already open.')
            else:
                self._set_window(window)

        def handle(message):
            if self.window is not window:
                return
            if 'keys' in message:
                self._window_input.feed(message['keys'])
            elif 'size' in message:
                window.size = terminal.Size(*message['size'])
                self._on_resize()

        def closed():
            if self.window is not window:  # we closed it
                return

            self._set_window(None)
            if not (self.user and self.preferences.close_to_background):
                self._current_menu.quit_app()

        self.loop.call_soon_threadsafe(attach)
        for received in window.read():
            self.loop.call_soon_threadsafe(handle, received)
        self.loop.call_soon_threadsafe(closed)

    def _get_layout(self):
        menu_layout = self._current_menu.get_layout()
        if self._current_menu.is_framed:
            menu_layout = Frame(menu_layout, title=self.header_string)

        if self._float_message_layout:
            menu_layout = FloatContainer(
                content=menu_layout,
                floats=[
                    Float(
                        content=self._float_message_layout
                    )
                ]
            )

        return menu_layout

    ######################
    # Overridden Methods #
    ######################

    @property
    def key_bindings(self):
        return self._current_menu.get_all_kb()

    @key_bindings.setter
    def key_bindings(self, value):
        return

    ##################
    # Custom Methods #
    ##################

    @property
    def version_string(self):
        return f'RiiTag-RPC v{VERSION}'

    @property
    def header_string(self):
        return f'RiiTag-RPC - {self._current_menu.name}'

    def set_menu(self, menu):
        if not issubclass(menu, menus.Menu):
            raise ValueError('menu must be a subclass of menus.Menu')

        if self._current_menu:
            self._current_menu.on_exit()

        self._current_menu = menu(self)
        if hasattr(self, '_is_running'):
            self.invalidate()
        self._current_menu.on_start()

        if menu is menus.SetupMenu and not self.window:
            log.warning('Login required')
            if self._tray:
                self.open_window()
            else:
                self.quit()

    def show_message(self, title, message, callback=None):
        cancel_button = Button('Cancel', handler=lambda: response_received(False))
        ok_button = Button('OK', handler=lambda: response_received(True))

        def response_received(is_ok):
            if callback:
                callback(is_ok)

            self._float_message_layout = None
            self.layout.focus_next()
            self.invalidate()

        message_frame = Frame(
            HSplit([
                Window(FormattedTextControl(HTML(message + '\n\n')), align=WindowAlign.CENTER),
                VSplit([
                    cancel_button,
                    ok_button
                ], padding=3, align=WindowAlign.CENTER)
            ], padding=1),
            title=title,
        )

        self._float_message_layout = message_frame
        self.layout.focus(cancel_button)
        self.invalidate()


def main():
    autostart.update_path()
    RiiTagApplication().run(in_background='--background' in sys.argv)


if __name__ == "__main__":
    main()
