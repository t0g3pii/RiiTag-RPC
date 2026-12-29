"""Shows the app in a window of another process, see window.py.

Closing a console window ends every program in it. The app itself therefore
never has one, so that the window can come and go while the app keeps running.
"""
import json
import queue
import threading
from contextlib import contextmanager, nullcontext

from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import DummyInput
from prompt_toolkit.key_binding.key_processor import KeyPress
from prompt_toolkit.keys import Keys
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.output.vt100 import Vt100_Output

from .instance import send_message

DEFAULT_SIZE = Size(rows=30, columns=120)


class WindowInput(DummyInput):
    """Keys that were pressed in the window."""

    def __init__(self):
        self._keys = []
        self._callback = None

    closed = False

    def feed(self, keys):
        for key, data in keys:
            try:
                key = Keys(key)
            except ValueError:  # a normal character
                pass
            self._keys.append(KeyPress(key, data))

        if self._callback:
            self._callback()

    def read_keys(self):
        keys, self._keys = self._keys, []
        return keys

    @contextmanager
    def attach(self, input_ready_callback):
        previous, self._callback = self._callback, input_ready_callback
        try:
            yield
        finally:
            self._callback = previous

    def detach(self):
        return nullcontext()


class WindowConnection:
    def __init__(self, connection, message):
        self.size = Size(*message['size'])
        self.color_depth = ColorDepth(message['color_depth'])

        self._connection = connection
        # The window doesn't read while the user selects text in it.
        # Don't let the app wait for that.
        self._queue = queue.Queue()
        threading.Thread(target=self._write, daemon=True).start()

    def send(self, **message):
        self._queue.put(message)

    def close(self, text=''):
        """Closes the window. The text is shown if it was opened in a terminal."""
        self.send(exit=text)
        self._queue.put(None)

    def _write(self):
        try:
            while (message := self._queue.get()) is not None:
                send_message(self._connection, **message)
            self._connection.close()
        except OSError:
            pass

    def read(self):
        """Yields messages until the window is closed."""
        try:
            with self._connection.makefile('rb') as file:
                for line in file:
                    yield json.loads(line)
        except (OSError, ValueError):
            pass

    def wait_closed(self, timeout):
        """Waits until everything was sent."""
        end = threading.Event()
        threading.Thread(target=lambda: (list(self.read()), end.set()), daemon=True).start()
        end.wait(timeout)


class WindowOutput(Vt100_Output):
    """Draws in the window, or nowhere if there is none."""

    def __init__(self):
        self.window: WindowConnection | None = None

        super().__init__(self, self._get_window_size, term='xterm-256color', enable_cpr=False)

    def _get_window_size(self):
        return self.window.size if self.window else DEFAULT_SIZE

    def get_default_color_depth(self):
        return self.window.color_depth if self.window else ColorDepth.DEPTH_24_BIT

    def flush(self):
        data = ''.join(self._buffer)
        self._buffer.clear()

        if data and self.window:
            self.window.send(output=data)
