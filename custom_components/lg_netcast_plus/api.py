"""Minimal async client for the LG NetCast ROAP/UDAP network interface.

Only the parts a Home Assistant integration needs: pairing, a few read
queries (polled state) and the two commands this integration exposes
(ChangeInputSource, AppExecute). The wire formats were determined against
a real LG 47LA6608 (NetCast 4.0, firmware V04.28.17) and cross-checked
with the open-source pylgnetcast library.
"""

from __future__ import annotations

import logging
import re
from xml.sax.saxutils import escape

import aiohttp

_LOGGER = logging.getLogger(__name__)

XML_DECL = '<?xml version="1.0" encoding="utf-8"?>'
HEADERS = {"Content-Type": "application/atom+xml"}
PORT = 8080
TIMEOUT = aiohttp.ClientTimeout(total=8)

# Full remote key table (HandleKeyInput values), verified against pylgnetcast
# and the device firmware. Names are what the `remote` entity accepts.
KEYS: dict[str, int] = {
    "POWER": 1,
    "NUMBER_0": 2,
    "NUMBER_1": 3,
    "NUMBER_2": 4,
    "NUMBER_3": 5,
    "NUMBER_4": 6,
    "NUMBER_5": 7,
    "NUMBER_6": 8,
    "NUMBER_7": 9,
    "NUMBER_8": 10,
    "NUMBER_9": 11,
    "UP": 12,
    "DOWN": 13,
    "LEFT": 14,
    "RIGHT": 15,
    "OK": 20,
    "HOME_MENU": 21,
    "BACK": 23,
    "VOLUME_UP": 24,
    "VOLUME_DOWN": 25,
    "MUTE_TOGGLE": 26,
    "CHANNEL_UP": 27,
    "CHANNEL_DOWN": 28,
    "BLUE": 29,
    "GREEN": 30,
    "RED": 31,
    "YELLOW": 32,
    "PLAY": 33,
    "PAUSE": 34,
    "STOP": 35,
    "FAST_FORWARD": 36,
    "REWIND": 37,
    "SKIP_FORWARD": 38,
    "SKIP_BACKWARD": 39,
    "RECORD": 40,
    "RECORDING_LIST": 41,
    "REPEAT": 42,
    "LIVE_TV": 43,
    "EPG": 44,
    "PROGRAM_INFORMATION": 45,
    "ASPECT_RATIO": 46,
    "EXTERNAL_INPUT": 47,
    "PIP_SECONDARY_VIDEO": 48,
    "SHOW_SUBTITLE": 49,
    "PROGRAM_LIST": 50,
    "TELE_TEXT": 51,
    "MARK": 52,
    "VIDEO_3D": 400,
    "LR_3D": 401,
    "DASH": 402,
    "PREVIOUS_CHANNEL": 403,
    "FAVORITE_CHANNEL": 404,
    "QUICK_MENU": 405,
    "TEXT_OPTION": 406,
    "AUDIO_DESCRIPTION": 407,
    "ENERGY_SAVING": 409,
    "AV_MODE": 410,
    "SIMPLINK": 411,
    "EXIT": 412,
    "RESERVATION_PROGRAM_LIST": 413,
    "PIP_CHANNEL_UP": 414,
    "PIP_CHANNEL_DOWN": 415,
    "SWITCH_VIDEO": 416,
    "APPS": 417,
}

# Named codes used directly by the media_player entity.
KEY_POWER = KEYS["POWER"]
KEY_VOLUME_UP = KEYS["VOLUME_UP"]
KEY_VOLUME_DOWN = KEYS["VOLUME_DOWN"]
KEY_MUTE = KEYS["MUTE_TOGGLE"]
KEY_PLAY = KEYS["PLAY"]
KEY_PAUSE = KEYS["PAUSE"]
KEY_STOP = KEYS["STOP"]
KEY_CHANNEL_UP = KEYS["CHANNEL_UP"]
KEY_CHANNEL_DOWN = KEYS["CHANNEL_DOWN"]


def resolve_key(command: str) -> int | None:
    """Map a remote command to a key code.

    Accepts a key name (case-insensitive, spaces or dashes for underscores,
    e.g. "home menu" or "HOME_MENU") or a raw numeric code as a string.
    Returns None if it cannot be resolved.
    """
    text = command.strip()
    if text.isdigit():
        return int(text)
    return KEYS.get(text.upper().replace(" ", "_").replace("-", "_"))


def create_session() -> aiohttp.ClientSession:
    """A dedicated session that opens a fresh connection per request.

    NetCast TVs are quirky HTTP servers: a request sent over a pooled
    keep-alive connection is answered with 200 but, for AuthKeyReq, the
    on-screen pairing code is only triggered on a *fresh* TCP connection.
    Home Assistant's shared session pools connections (and the built-in
    lg_netcast integration may hold some open to the same TV), so this
    integration uses its own session with ``force_close`` instead, which
    behaves like curl / the requests-based pylgnetcast library.
    """
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True))


class LgNetcastError(Exception):
    """Any failure talking to the TV."""


class LgNetcastAuthError(LgNetcastError):
    """Pairing code rejected / no session."""


def _find(xml: str, tag: str) -> str:
    """Return the text of the first <tag>…</tag>, or '' (the TV's XML is simple)."""
    match = re.search(rf"<{tag}>(.*?)</{tag}>", xml, re.S)
    return match.group(1).strip() if match else ""


def _blocks(xml: str) -> list[str]:
    """Return the inner text of every <data>…</data> block."""
    return re.findall(r"<data>(.*?)</data>", xml, re.S)


def _to_int(value: str, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class LgNetcastClient:
    """Talks to one TV. A session id is cached and refreshed on 401."""

    def __init__(
        self, host: str, access_token: str, websession: aiohttp.ClientSession
    ) -> None:
        self._host = host
        self._token = access_token
        self._web = websession
        self._session_id: str | None = None
        self._base = f"http://{host}:{PORT}"

    # ------------------------------------------------------------------ #
    # Low-level HTTP
    # ------------------------------------------------------------------ #
    async def _post(self, path: str, body: str) -> tuple[int, str]:
        try:
            async with self._web.post(
                self._base + path,
                data=body.encode("utf-8"),
                headers=HEADERS,
                timeout=TIMEOUT,
            ) as resp:
                return resp.status, await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LgNetcastError(f"POST {path} failed: {err}") from err

    async def _get(self, path: str) -> tuple[int, str]:
        status, raw = await self._get_raw(path)
        return status, raw.decode("utf-8", "replace")

    async def _get_raw(self, path: str) -> tuple[int, bytes]:
        try:
            async with self._web.get(self._base + path, timeout=TIMEOUT) as resp:
                return resp.status, await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LgNetcastError(f"GET {path} failed: {err}") from err

    # ------------------------------------------------------------------ #
    # Pairing
    # ------------------------------------------------------------------ #
    async def display_pair_key(self) -> None:
        """Ask the TV to show the 6-digit pairing code on screen."""
        status, _ = await self._post(
            "/roap/api/auth", f"{XML_DECL}<auth><type>AuthKeyReq</type></auth>"
        )
        if status != 200:
            raise LgNetcastError(f"AuthKeyReq returned {status}")

    async def authenticate(self, token: str | None = None) -> str:
        """Exchange the pairing code for a session id."""
        if token is not None:
            self._token = token
        body = (
            f"{XML_DECL}<auth><type>AuthReq</type>"
            f"<value>{escape(self._token)}</value></auth>"
        )
        status, text = await self._post("/roap/api/auth", body)
        if status != 200:
            raise LgNetcastAuthError(f"AuthReq returned {status}")
        session = _find(text, "session")
        if not session:
            raise LgNetcastAuthError("no session id in auth response")
        self._session_id = session
        return session

    async def _ensure_session(self) -> None:
        if self._session_id is None:
            await self.authenticate()

    # ------------------------------------------------------------------ #
    # Queries (read-only, safe to poll)
    # ------------------------------------------------------------------ #
    async def _query(self, path: str) -> str:
        await self._ensure_session()
        status, text = await self._get(path)
        if status == 401:  # session expired -> re-auth once
            self._session_id = None
            await self._ensure_session()
            status, text = await self._get(path)
        if status != 200:
            raise LgNetcastError(f"query {path} returned {status}")
        return text

    async def get_device_uuid(self) -> str:
        """Stable id for the config entry; '' if unavailable."""
        try:
            _, text = await self._get("/udap/api/data?target=rootservice.xml")
        except LgNetcastError:
            return ""
        return _find(text, "uuid")

    async def get_volume(self) -> dict:
        xml = await self._query("/roap/api/data?target=volume_info")
        return {
            "level": _to_int(_find(xml, "level")),
            "muted": _find(xml, "mute") == "true",
            # The TV reports its own scale; fall back to 100 if it is missing.
            "max": _to_int(_find(xml, "maxLevel"), 100) or 100,
        }

    async def get_current_input(self) -> dict:
        xml = await self._query("/roap/api/data?target=cur_channel")
        return {
            "name": _find(xml, "inputSourceName"),
            "label": _find(xml, "labelName"),
            "type": _to_int(_find(xml, "inputSourceType")),
            "idx": _to_int(_find(xml, "inputSourceIdx")),
            # Channel info; only meaningful on a TV tuner input (empty on HDMI).
            "chtype": _find(xml, "chtype"),
            "chname": _find(xml, "chname"),
            "progname": _find(xml, "progName"),
            "major": _to_int(_find(xml, "displayMajor"), -1),
        }

    async def get_screen_image(self) -> bytes:
        """The live screen as a JPEG (re-authenticates once on 401)."""
        await self._ensure_session()
        path = "/roap/api/data?target=screen_image"
        status, data = await self._get_raw(path)
        if status == 401:
            self._session_id = None
            await self._ensure_session()
            status, data = await self._get_raw(path)
        if status != 200:
            raise LgNetcastError(f"screen_image returned {status}")
        return data

    async def get_inputs(self) -> list[dict]:
        """Labelled input list (HDMI1 'TV', HDMI3 'Amazon FireTV', …)."""
        xml = await self._query("/roap/api/data?target=inputsrc_list")
        out: list[dict] = []
        for block in _blocks(xml):
            name = _find(block, "inputSourceName")
            if not name:
                continue  # skip the empty 'smart' slot
            out.append(
                {
                    "name": name,
                    "label": _find(block, "inputSourceLabel"),
                    "type": _to_int(_find(block, "inputSourceType")),
                    "idx": _to_int(_find(block, "inputSourceIdx")),
                }
            )
        return out

    async def get_app_count(self, app_type: int = 1) -> int:
        """Number of apps of a category (type 1 = the installed user list)."""
        xml = await self._query(
            f"/roap/api/data?target=appnum_get&type={int(app_type)}"
        )
        return _to_int(_find(xml, "number"))

    async def get_apps(self) -> list[dict]:
        """Installed apps (Netflix, YouTube, …) with their launch id."""
        # Size the query from appnum_get instead of guessing a large number;
        # fall back to a generous constant if the count query fails.
        try:
            number = await self.get_app_count(1) or 1024
        except LgNetcastError:
            number = 1024
        xml = await self._query(
            f"/udap/api/data?target=applist_get&type=1&index=1&number={number}"
        )
        out: list[dict] = []
        for block in _blocks(xml):
            auid = _find(block, "auid")
            name = _find(block, "name")
            if not auid or not name:
                continue
            out.append({"auid": auid, "name": name, "cpid": _find(block, "cpid")})
        return out

    # ------------------------------------------------------------------ #
    # Commands (change TV state)
    # ------------------------------------------------------------------ #
    async def _command(self, inner: str) -> None:
        await self._ensure_session()
        body = (
            f"{XML_DECL}<command><session>{self._session_id}</session>{inner}</command>"
        )
        status, _ = await self._post("/roap/api/command", body)
        if status == 401:
            self._session_id = None
            await self._ensure_session()
            body = (
                f"{XML_DECL}<command><session>{self._session_id}</session>"
                f"{inner}</command>"
            )
            status, _ = await self._post("/roap/api/command", body)
        if status != 200:
            raise LgNetcastError(f"command returned {status}")

    async def select_input(self, src_type: int, idx: int) -> None:
        await self._command(
            f"<type>ChangeInputSource</type>"
            f"<inputSourceType>{int(src_type)}</inputSourceType>"
            f"<inputSourceIdx>{int(idx)}</inputSourceIdx>"
        )

    async def launch_app(self, auid: str, appname: str) -> None:
        await self._command(
            f"<type>AppExecute</type><auid>{escape(auid)}</auid>"
            f"<appname>{escape(appname)}</appname><contentid></contentid>"
        )

    async def terminate_app(self, auid: str) -> None:
        """Close a running NetCast app by its auid (AppExecute's counterpart)."""
        await self._command(f"<type>AppTerminate</type><auid>{escape(auid)}</auid>")

    async def send_key(self, code: int) -> None:
        await self._command(f"<type>HandleKeyInput</type><value>{int(code)}</value>")
