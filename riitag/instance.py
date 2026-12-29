"""Lets a newly started RiiTag-RPC talk to one that is already running."""
import json
import os
import secrets
import socket
import threading
import time

from .util import get_cache

INSTANCE_FILE = 'instance.json'
TIMEOUT = 2


class InstanceServer:
    """Announces this instance and listens for commands of other instances.

    Only accepts connections from this computer. The secret makes sure that
    they come from the same user (and not e.g. from a website).
    """

    def __init__(self, kind, on_quit=None, on_show=None):
        self.kind = kind
        self._commands = {'quit': on_quit, 'show': on_show}
        self._secret = secrets.token_hex(16)

        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.bind(('127.0.0.1', 0))
        self._socket.listen()

    def start(self):
        fd = os.open(get_cache(INSTANCE_FILE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as file:
            json.dump({'port': self._socket.getsockname()[1], 'secret': self._secret}, file)

        threading.Thread(target=self._serve, daemon=True).start()

    def close(self):
        self._socket.close()

        instance = _read_instance()
        if instance and instance.get('secret') == self._secret:
            try:
                os.remove(get_cache(INSTANCE_FILE))
            except OSError:
                pass

    def _serve(self):
        while True:
            try:
                connection, _ = self._socket.accept()
            except OSError:  # closed
                return

            with connection:
                try:
                    connection.settimeout(TIMEOUT)
                    secret, _, command = connection.recv(256).decode().partition(' ')
                    if not secrets.compare_digest(secret, self._secret):
                        continue

                    connection.sendall(self.kind.encode())
                except (OSError, ValueError, TypeError):
                    continue

            if callback := self._commands.get(command):
                callback()


def _read_instance():
    try:
        with open(get_cache(INSTANCE_FILE)) as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def send(command):
    """Sends a command to the running instance.

    :return: 'window' or 'background', None if there is no running instance.
    """
    instance = _read_instance()
    if not instance:
        return None

    try:
        with socket.create_connection(('127.0.0.1', instance['port']), timeout=TIMEOUT) as connection:
            connection.sendall(f'{instance["secret"]} {command}'.encode())
            return connection.recv(256).decode() or None
    except (OSError, ValueError, KeyError):
        return None


def stop_background():
    """Stops the instance in the background, if there is one."""
    if send('ping') != 'background':
        return False

    send('quit')
    for _ in range(50):
        if send('ping') != 'background':
            break
        time.sleep(0.1)

    return True
