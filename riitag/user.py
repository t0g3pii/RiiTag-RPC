from __future__ import annotations

import datetime
import time

import requests

from .exceptions import RiitagNotFoundError

RIITAG_ENDPOINT = 'https://riitag.t0g3pii.de/{}/json'
HEADERS = {'User-Agent': 'RiiTag-RPC WatchThread v2'}
REQUEST_TIMEOUT = 15


class RiitagGame:
    def __init__(self, **kwargs):
        self.game_id = kwargs.get('game_id')
        self.name = kwargs.get('name')
        self.console = kwargs.get('console')
        self.region = kwargs.get('region')
        self.cover_url = kwargs.get('cover_url')

        self.time = kwargs.get('time')
        if self.time:
            self.time = datetime.datetime.utcfromtimestamp(self.time)

    def __bool__(self):
        return bool(self.game_id)


class RiitagInfo:
    def __init__(self, **kwargs):
        self.name = kwargs.get('user', {}).get('name')
        self.id = kwargs.get('user', {}).get('id')
        self.games = kwargs.get('game_data', {}).get('games', [])

        last_played = kwargs.get('game_data', {}).get('last_played') or {}
        self.last_played = RiitagGame(**last_played)

        self.outdated = False

    def __bool__(self):
        return bool(self.name or self.id or self.games)

    def __eq__(self, other):
        if not isinstance(other, RiitagInfo):
            return False

        return self.last_played == other.last_played and self.outdated == other.outdated


class RiitagTitleResolver:
    UNKNOWN_TITLE = 'Unknown'
    WII_TITLES_URL = 'https://www.gametdb.com/wiitdb.txt?LANG=EN'
    WIIU_TITLES_URL = 'https://www.gametdb.com/wiiutdb.txt?LANG=EN'

    UPDATE_EVERY = datetime.timedelta(days=1)
    RETRY_AFTER = datetime.timedelta(minutes=10)
    TIMEOUT = 5

    def __init__(self):
        self.game_ids: dict[(str, str), str] = {}
        self._last_update = datetime.datetime(year=1, month=1, day=1)

    def update_maybe(self):
        now = datetime.datetime.now()
        if (now - self._last_update) >= self.UPDATE_EVERY:
            self.update()
            return True
        return False

    def update(self):
        wii_db = self._get_data(self.WII_TITLES_URL)
        for game_id, name in wii_db.items():
            self.game_ids[('wii', game_id)] = name

        wiiu_db = self._get_data(self.WIIU_TITLES_URL)
        for game_id, name in wiiu_db.items():
            self.game_ids[('wiiu', game_id)] = name

        self._last_update = datetime.datetime.now()
        if not wii_db or not wiiu_db:
            # GameTDB is unavailable, don't wait a whole day to try again
            self._last_update += self.RETRY_AFTER - self.UPDATE_EVERY

    def get_game_name(self, console: str, game_id: str):
        return self.game_ids.get((console.lower(), game_id.upper()), self.UNKNOWN_TITLE)

    def resolve(self, game: RiitagGame):
        name = game.name
        if not name:
            # RiiTag doesn't know the name, so ask GameTDB
            self.update_maybe()
            name = self.get_game_name(game.console, game.game_id)

        return RiitagTitle(name, game.console, game.cover_url)

    def _get_data(self, url: str):
        try:
            r = requests.get(url, headers=HEADERS, timeout=self.TIMEOUT)
            r.raise_for_status()

            return self._parse_db(r.text)
        except requests.RequestException:
            return {}

    def _parse_db(self, db: str):
        res = {}
        for line in db.splitlines():
            game_id, title = line.split(' = ')
            if game_id == 'TITLES':
                continue

            res[game_id] = title
        return res


class RiitagTitle:
    NOTFOUND_URL = 'https://discord.dolphin-emu.org/cover-art/unknown.png'
    COVER_TIMEOUT = 15
    COVER_RETRY_AFTER = 600
    CONSOLE_NAMES = {
        'wii': 'Wii',
        'wiiu': 'Wii U',
        '3ds': 'Nintendo 3DS',
        'switch': 'Nintendo Switch',
    }

    # The presence is updated every few seconds, so remember which covers exist.
    # URL -> time of the next check (None if the cover exists)
    _checked_covers: dict[str, float | None] = {}

    def __init__(self, name: str, console: str, cover_url: str | None):
        self.name = name
        self.console = console
        self.cover_url = cover_url

    @property
    def console_name(self):
        console = self.console.lower()
        return self.CONSOLE_NAMES.get(console, console)

    def get_cover_url(self):
        if not self.cover_url:
            return self.NOTFOUND_URL

        next_check = self._checked_covers.get(self.cover_url, 0)
        if next_check is not None and time.monotonic() >= next_check:
            next_check = None if self._cover_exists() else time.monotonic() + self.COVER_RETRY_AFTER
            self._checked_covers[self.cover_url] = next_check

        return self.cover_url if next_check is None else self.NOTFOUND_URL

    def _cover_exists(self):
        try:
            with requests.get(self.cover_url, headers=HEADERS, timeout=self.COVER_TIMEOUT, stream=True) as r:
                return r.status_code == 200
        except requests.RequestException:
            return False


class User:
    def __init__(self, **kwargs):
        """Represents a RiiTag / Discord user."""
        self.id = kwargs.get('id')
        self.username = kwargs.get('username')
        self.discriminator = kwargs.get('discriminator')
        self.avatar = kwargs.get('avatar')
        self.locale = kwargs.get('locale')

        self.riitag = None

    def fetch_riitag(self):
        url = RIITAG_ENDPOINT.format(self.id)

        try:
            r = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
        except requests.exceptions.RequestException:
            self.riitag = None

            return

        data = r.json()
        if error := data.get('error'):
            raise RiitagNotFoundError(error)

        riitag = RiitagInfo(**data)
        self.riitag = riitag

        return riitag
