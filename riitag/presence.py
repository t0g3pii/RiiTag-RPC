import asyncio
import calendar
import sys

import pypresence
import pypresence.utils
from pypresence import PyPresenceException

from .user import RiitagInfo, RiitagTitleResolver

resolver = RiitagTitleResolver()

_original_test_ipc_path = pypresence.utils.test_ipc_path


def _test_ipc_path(path):
    """Replaces the check of pypresence 4.6, which often crashes on Windows.

    pypresence opens Discord's pipe right after it has checked that it exists.
    At this point the pipe is often still busy ("Invalid argument"). Pipes only
    exist while Discord is running, so there is no need to open it on Windows.
    """
    if sys.platform == 'win32':
        return True

    try:
        return _original_test_ipc_path(path)
    except OSError:
        return False


pypresence.utils.test_ipc_path = _test_ipc_path


def format_presence(riitag_info: RiitagInfo):
    last_played = riitag_info.last_played
    if not last_played:
        return {}

    start_timestamp = calendar.timegm(last_played.time.utctimetuple())

    title = resolver.resolve(last_played)

    # Use the game as the name of the activity, so that Discord shows it
    # everywhere, even while streaming ("Streaming RiiTag" otherwise).
    # Without a name, Discord falls back to "RiiTag".
    name = None
    if title.name != resolver.UNKNOWN_TITLE:
        name = title.name[:128]  # limit of Discord

    return {
        'name': name,
        'details': f'Playing on {title.console_name}',
        'state': 'via RiiTag',
        'start': start_timestamp,

        'large_image': title.get_cover_url(),
        'large_text': title.name[:128],

        'small_image': 'logo',
        'small_text': 'riitag.t0g3pii.de',

        'buttons': [
            {'label': 'View RiiTag', 'url': f'https://riitag.t0g3pii.de/user/{riitag_info.id}'}
        ]
    }


class Presence(pypresence.Presence):
    async def handshake(self):
        # Discord sometimes doesn't answer, pypresence would wait forever
        try:
            await asyncio.wait_for(super().handshake(), self.connection_timeout)
        except asyncio.TimeoutError:
            raise pypresence.ConnectionTimeout


class RPCHandler:
    def __init__(self, client_id, on_error=None):
        self._presence = Presence(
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
        except (OSError, PyPresenceException):
            self._disconnect()
            return False
        else:
            self._is_connected = True
            return True

    def _disconnect(self):
        self._is_connected = False
        if self._presence.sock_writer:
            self._presence.sock_writer.close()
            self._presence.sock_writer = None

    def clear(self):
        if not self._is_connected:
            return  # Discord removes the status on its own

        try:
            self._presence.clear()
        except pypresence.ResponseTimeout:
            # clear can timeout when using arRPC
            # see: https://github.com/RiiConnect24/RiiTag-RPC/issues/29
            pass
        except (OSError, PyPresenceException):
            self._disconnect()

    def set_presence(self, **options):
        # Discord may have been closed or restarted in the meantime
        if not self._is_connected and not self.connect():
            raise pypresence.DiscordNotFound

        try:
            self._presence.update(**options)
        except (pypresence.ResponseTimeout, pypresence.ServerError):
            raise  # still connected
        except (OSError, PyPresenceException) as error:
            self._disconnect()
            raise pypresence.DiscordNotFound from error

    def show_riitag(self, riitag_info: RiitagInfo):
        """Shows the last played game, or nothing if it was too long ago.

        :return: the title of the game, None if nothing is shown.
        """
        if riitag_info.outdated or not riitag_info.last_played:
            self.clear()
            return None

        self.set_presence(**format_presence(riitag_info))
        return resolver.resolve(riitag_info.last_played)
