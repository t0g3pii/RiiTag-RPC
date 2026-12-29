"""The icon next to the clock (only on Windows)."""
from .util import resource_path


class Tray:
    def __init__(self, on_open, on_view, on_exit):
        import pystray
        from PIL import Image

        self._status = 'Starting...'
        self._icon = pystray.Icon(
            'RiiTag-RPC',
            icon=Image.open(resource_path('icon.ico')),
            title='RiiTag-RPC',
            menu=pystray.Menu(
                pystray.MenuItem(lambda _: self._status, None, enabled=False),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('Open', lambda: on_open(), default=True),
                pystray.MenuItem('View RiiTag', lambda: on_view()),
                pystray.MenuItem('Exit', lambda: on_exit())
            )
        )

    def start(self):
        self._icon.run_detached()

    def stop(self):
        self._icon.stop()

    def set_status(self, status):
        self._status = status
        self._icon.title = f'RiiTag-RPC - {status}'[:127]  # limit of Windows
        self._icon.update_menu()
