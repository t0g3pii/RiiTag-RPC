"""The window: shows what the app draws and sends the pressed keys to it."""
import asyncio
import json
import os
import sys
import time

from prompt_toolkit.input import create_input
from prompt_toolkit.output import create_output

from . import instance
from .console import enable_escape_codes, ensure_console, show
from .util import get_cache, spawn

START_TIMEOUT = 60
LEAVE_FULL_SCREEN = '\x1b[?1049l\x1b[?25h\x1b[0m'


def _write(text):
    sys.stdout.buffer.write(text.encode('utf-8', 'replace'))
    sys.stdout.buffer.flush()


def _get_size():
    try:
        columns, rows = os.get_terminal_size(1)
    except OSError:
        return [30, 120]

    # Windows would start a new line after the last column
    return [rows, columns - 1 if sys.platform == 'win32' else columns]


def _wait_for_app():
    """Starts the app if it isn't running yet."""
    if instance.request('ping'):
        return True

    _write('Starting RiiTag-RPC...\r\n')
    process = spawn('--server')

    end = time.monotonic() + START_TIMEOUT
    while time.monotonic() < end:
        if instance.request('ping'):
            return True
        if process.poll() is not None:
            break
        time.sleep(0.1)

    return False


def run():
    ensure_console()
    enable_escape_codes()

    message = None
    if _wait_for_app():
        connection = instance.connect(
            'attach',
            size=_get_size(),
            color_depth=create_output(sys.stdout).get_default_color_depth().value
        )
        if connection:
            connection.settimeout(None)
            message = asyncio.run(_show(connection))

    if message is None:  # the app is gone without saying goodbye
        _write(
            f'{LEAVE_FULL_SCREEN}\r\nRiiTag-RPC stopped unexpectedly :/\r\n\r\n'
            f'Need help? Send us this file: {get_cache("riitag-rpc.log")}\r\n\r\nPress enter to exit.\r\n'
        )
        try:
            input()
        except EOFError:
            pass
        sys.exit(1)

    if message:
        print(message)


async def _show(connection):
    """:return: the last words of the app, None if it crashed."""
    reader, writer = await asyncio.open_connection(sock=connection, limit=2 ** 24)
    loop = asyncio.get_running_loop()
    console = create_input()

    def send(**message):
        writer.write(json.dumps(message).encode() + b'\n')

    def send_keys(keys):
        if keys:
            send(keys=[[getattr(key.key, 'value', key.key), key.data] for key in keys])

    def on_input():
        send_keys(console.read_keys())
        if console.closed:
            writer.close()
            return

        # A single escape could also be the start of a longer key sequence
        loop.call_later(0.1, lambda: send_keys(console.flush_keys()))

    async def watch_size():
        size = _get_size()
        while True:
            await asyncio.sleep(0.2)
            if size != (size := _get_size()):
                send(size=size)

    size_task = asyncio.create_task(watch_size())
    try:
        with console.raw_mode(), console.attach(on_input):
            while line := await reader.readline():
                message = json.loads(line)
                if 'output' in message:
                    _write(message['output'])
                elif 'show' in message:
                    show()
                elif 'exit' in message:
                    return message['exit']
    except OSError:
        pass
    finally:
        size_task.cancel()
        writer.close()

    return None
