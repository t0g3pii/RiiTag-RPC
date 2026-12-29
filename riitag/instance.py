"""Lets the windows talk to the one process that runs RiiTag-RPC.

The connection only accepts programs on this computer, and the secret makes
sure that they belong to the same user (and are not e.g. a website).
Every message is a line of JSON.
"""
import json
import os
import secrets
import socket
import threading

from .util import get_cache

INSTANCE_FILE = 'instance.json'
TIMEOUT = 2


class InstanceServer:
    def __init__(self, on_command):
        """
        :param on_command: is called with the connection and the first message.
            Returns True if it keeps the connection.
        """
        self._on_command = on_command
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

            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def _handle(self, connection):
        keep = False
        try:
            connection.settimeout(TIMEOUT)
            message = json.loads(connection.makefile('rb', buffering=0).readline(4096))
            if secrets.compare_digest(message['secret'], self._secret):
                connection.settimeout(None)
                keep = self._on_command(connection, message)
        except (OSError, ValueError, TypeError, KeyError):
            pass
        finally:
            if not keep:
                connection.close()


def send_message(connection, **message):
    connection.sendall(json.dumps(message).encode() + b'\n')


def _read_instance():
    try:
        with open(get_cache(INSTANCE_FILE)) as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def connect(command, **data):
    """Sends a command to the running instance.

    :return: the connection, None if there is no running instance.
    """
    instance = _read_instance()
    if not instance:
        return None

    try:
        connection = socket.create_connection(('127.0.0.1', instance['port']), timeout=TIMEOUT)
        send_message(connection, secret=instance['secret'], command=command, **data)
        return connection
    except (OSError, KeyError, TypeError):
        return None


def request(command):
    """Sends a command to the running instance.

    :return: 'window' or 'background', None if there is no running instance.
    """
    connection = connect(command)
    if not connection:
        return None

    with connection:
        try:
            return json.loads(connection.makefile('rb').readline())['state']
        except (OSError, ValueError, KeyError):
            return None
