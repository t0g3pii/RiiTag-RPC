import json
import logging
import sys
import threading
import traceback
import uuid

from riitag import launch

# Has to happen first, everything else may need the console window
IS_BACKGROUND = launch.is_background()

import nest_asyncio
import sentry_sdk
from prompt_toolkit.application import Application, DummyApplication, get_app
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.layout import Layout, DynamicContainer, FloatContainer, \
    Float, FormattedTextControl
from prompt_toolkit.layout.containers import HSplit, VSplit, Window, WindowAlign
from prompt_toolkit.shortcuts import set_title
from prompt_toolkit.widgets import Button
from prompt_toolkit.widgets import Frame

import menus
from riitag import autostart, background, console, instance, oauth2, user, watcher, presence, preferences
from riitag.util import get_cache, is_bundled, resource_path, spawn

nest_asyncio.apply()


def on_error(exc_type, exc_value, exc_traceback):
    if IS_BACKGROUND:
        logging.getLogger('riitag').error('Unexpected error', exc_info=(exc_type, exc_value, exc_traceback))
        return

    app: RiiTagApplication = get_app()
    if not isinstance(app, DummyApplication):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        app.invalidate()

        app.show_message(
            'Whoops!',
            'An unexpected error has occured.\n'
            'The exception will be reported so the developers can look into it.\n\n'
            'Need help? Contact us with this ID so we can help you out:\n' +
            (get_user_id() or '<not found>') + '\n\n' +
            'Reported exception:\n' +
            f'{exc_type.__name__} - {exc_value or "<no except value>"}'
        )
        return

    print()
    print(
        '+-------------------------------------------------------+\n'
        'RiiTag-RPC failed to start :/ \n\n'
        'Please contact us with this ID so we can help you out:\n' +
        (get_user_id() or '<not found>') + '\n' +
        '+-------------------------------------------------------+'
    )
    print()

    print('** Original exception was: **')
    traceback.print_exception(exc_value)
    print()
    print('** Press Enter to exit **')
    input()
    sys.exit(1)


def on_thread_error(args):
    on_error(args.exc_type, args.exc_value, args.exc_traceback)


sys.excepthook = on_error
threading.excepthook = on_thread_error

try:
    # prepare cache dir early so we can spot errors sooner
    get_cache('')
except OSError:
    print('ERROR: Could not create cache directory.')
    print('Please check file permissions and try again.')
    print()
    print('Press enter to exit.')
    input()
    sys.exit(1)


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


class RiiTagApplication(Application):
    def __init__(self, *args, **kwargs):
        self._current_menu: menus.Menu | None = None
        self._float_message_layout = None

        self.preferences = preferences.Preferences.load(get_cache('prefs.json'))
        self.oauth_client = oauth2.OAuth2Client(CONFIG.get('oauth2'))
        self.rpc_handler = presence.RPCHandler(
            CONFIG.get('rpc', {}).get('client_id')
        )

        self.set_menu(menus.SplashScreen)
        set_title(self.version_string)

        super().__init__(*args, **kwargs,
                         layout=Layout(DynamicContainer(self._get_layout)),
                         full_screen=True)

        self.token: oauth2.OAuth2Token | None = None
        self.user: user.User | None = None

        self.riitag_watcher: watcher.RiitagWatcher | None = None
        self.continue_in_background = False

        self.oauth_client.start_server(CONFIG.get('port', 4000))

    def skip_splash(self):
        if isinstance(self._current_menu, menus.SplashScreen):
            self._current_menu.skip()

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
    if IS_BACKGROUND:
        background.BackgroundApp(CONFIG).run()
        return

    application = RiiTagApplication()
    server = instance.InstanceServer('window', on_show=console.show)
    server.start()
    autostart.update_path()

    def on_window_close():
        server.close()
        if application.user and application.preferences.close_to_background:
            spawn('--background')

    console.on_close(on_window_close)
    try:
        application.run(pre_run=application.skip_splash if launch.skip_splash else None)
    finally:
        server.close()

    if application.continue_in_background:
        spawn('--background')


if __name__ == "__main__":
    main()
