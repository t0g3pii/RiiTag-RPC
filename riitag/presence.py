import calendar
import errno
import sys

import pypresence
import pypresence.utils
from pypresence.types import StatusDisplayType

from .user import RiitagInfo, RiitagTitleResolver

resolver = RiitagTitleResolver()

_original_test_ipc_path = pypresence.utils.test_ipc_path


def _test_ipc_path(path):
    """Replaces the check of pypresence 4.6, which crashes if the pipe is busy.

    On Windows, pypresence opens Discord's pipe twice in a row, so the second
    attempt often fails with "Invalid argument" (= pipe is busy). This means
    that Discord is running, connecting to the pipe waits until it is free.
    """
    try:
        return _original_test_ipc_path(path)
    except OSError as error:
        return sys.platform == 'win32' and error.errno == errno.EINVAL


pypresence.utils.test_ipc_path = _test_ipc_path


def format_presence(riitag_info: RiitagInfo):
    last_played = riitag_info.last_played
    if not last_played:
        return {}

    start_timestamp = calendar.timegm(last_played.time.utctimetuple())

    title = resolver.resolve(last_played)

    # Show the game instead of "RiiTag" in the member list,
    # but don't show "Playing Unknown" if we don't know its name.
    if title.name == resolver.UNKNOWN_TITLE:
        status_display_type = StatusDisplayType.NAME
    else:
        status_display_type = StatusDisplayType.DETAILS

    return {
        'status_display_type': status_display_type,
        'details': title.name[:128],  # limit of Discord
        'state': f'Playing on {title.console_name}',
        'start': start_timestamp,

        'large_image': title.get_cover_url(),
        'large_text': title.name[:128],

        'small_image': 'logo',
        'small_text': 'riitag.t0g3pii.de',

        'buttons': [
            {'label': 'View RiiTag', 'url': f'https://riitag.t0g3pii.de/user/{riitag_info.id}'}
        ]
    }


class RPCHandler:
    def __init__(self, client_id, on_error=None):
        self._presence = pypresence.Presence(
            client_id=client_id,
            response_timeout=5,
            connection_timeout=5,
            handler=None
        )

        self._on_error = on_error

        self._is_connected = False
        self._error_count = 0

    @property
    def is_connected(self):
        return self._is_connected

    def _error_handler(self, exception, future):
        self._error_count += 1
        if self._error_count >= 3:
            if self._on_error:
                self._on_error(exception, future)

    def connect(self):
        try:
            self._presence.connect()
        except (OSError, pypresence.PyPresenceException):
            self._is_connected = False
            return False
        else:
            self._is_connected = True
            return True

    def clear(self):
        try:
            self._presence.clear()
        except pypresence.ResponseTimeout:
            # clear can timeout when using arRPC
            # see: https://github.com/RiiConnect24/RiiTag-RPC/issues/29
            pass

    def set_presence(self, **options):
        self._presence.update(**options)
