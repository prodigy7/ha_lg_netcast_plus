"""Tests for the LG NetCast ROAP/UDAP client (no real TV needed).

The low-level HTTP methods (`_post`/`_get`) are replaced with canned
responses so the parsing and command-building logic is tested without a
network or a specific aiohttp version.
"""

from __future__ import annotations

import pytest

from custom_components.lg_netcast_plus.api import (
    LgNetcastAuthError,
    LgNetcastClient,
    _blocks,
    _find,
    _to_int,
)


def _client() -> LgNetcastClient:
    return LgNetcastClient("tv", "123456", websession=object())


# ---------------------------------------------------------------- helpers --
def test_find_returns_first_match() -> None:
    assert _find("<a>x</a><a>y</a>", "a") == "x"
    assert _find("<b> 5 </b>", "b") == "5"
    assert _find("<none/>", "a") == ""


def test_blocks_splits_data_sections() -> None:
    assert _blocks("<r><data>one</data><data>two</data></r>") == ["one", "two"]


def test_to_int_is_lenient() -> None:
    assert _to_int("7") == 7
    assert _to_int("") == 0
    assert _to_int("x", 3) == 3


# ------------------------------------------------------------------- auth --
@pytest.mark.asyncio
async def test_authenticate_extracts_session(monkeypatch) -> None:
    client = _client()

    async def fake_post(path, body):
        assert path == "/roap/api/auth"
        return 200, "<envelope><session>99</session></envelope>"

    monkeypatch.setattr(client, "_post", fake_post)
    assert await client.authenticate("123456") == "99"
    assert client._session_id == "99"


@pytest.mark.asyncio
async def test_authenticate_rejects_without_session(monkeypatch) -> None:
    client = _client()

    async def fake_post(path, body):
        return 200, "<envelope/>"

    monkeypatch.setattr(client, "_post", fake_post)
    with pytest.raises(LgNetcastAuthError):
        await client.authenticate("123456")


# --------------------------------------------------------------- queries --
@pytest.mark.asyncio
async def test_get_inputs_skips_unnamed_slot(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"
    xml = (
        "<root>"
        "<data><inputSourceName>HDMI_1</inputSourceName>"
        "<inputSourceLabel>TV</inputSourceLabel>"
        "<inputSourceType>6</inputSourceType>"
        "<inputSourceIdx>4</inputSourceIdx></data>"
        "<data><inputSourceName></inputSourceName>"
        "<inputSourceType>0</inputSourceType>"
        "<inputSourceIdx>8</inputSourceIdx></data>"
        "</root>"
    )

    async def fake_get(path):
        assert "inputsrc_list" in path
        return 200, xml

    monkeypatch.setattr(client, "_get", fake_get)
    assert await client.get_inputs() == [
        {"name": "HDMI_1", "label": "TV", "type": 6, "idx": 4}
    ]


@pytest.mark.asyncio
async def test_get_volume_parses_mute(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"

    async def fake_get(path):
        return (
            200,
            "<r><level>12</level><mute>true</mute>"
            "<minLevel>0</minLevel><maxLevel>100</maxLevel></r>",
        )

    monkeypatch.setattr(client, "_get", fake_get)
    assert await client.get_volume() == {"level": 12, "muted": True, "max": 100}


@pytest.mark.asyncio
async def test_get_volume_defaults_max_when_missing(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"

    async def fake_get(path):
        # No maxLevel in the response -> scale must fall back to 100.
        return 200, "<r><level>5</level><mute>false</mute></r>"

    monkeypatch.setattr(client, "_get", fake_get)
    assert await client.get_volume() == {"level": 5, "muted": False, "max": 100}


@pytest.mark.asyncio
async def test_get_app_count_parses_number(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"

    async def fake_get(path):
        assert "appnum_get" in path
        return 200, "<r><data><type>1</type><number>26</number></data></r>"

    monkeypatch.setattr(client, "_get", fake_get)
    assert await client.get_app_count(1) == 26


@pytest.mark.asyncio
async def test_get_apps_parses_entries(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"
    xml = (
        "<root>"
        "<data><auid>00000000000112ae</auid><name>Netflix</name>"
        "<cpid>netflix</cpid></data>"
        "<data><name>broken, no auid</name></data>"
        "</root>"
    )

    async def fake_get(path):
        return 200, xml

    monkeypatch.setattr(client, "_get", fake_get)
    apps = await client.get_apps()
    assert apps == [{"auid": "00000000000112ae", "name": "Netflix", "cpid": "netflix"}]


# -------------------------------------------------------------- commands --
@pytest.mark.asyncio
async def test_select_input_builds_command(monkeypatch) -> None:
    client = _client()
    client._session_id = "7"
    sent: dict[str, str] = {}

    async def fake_post(path, body):
        sent["path"] = path
        sent["body"] = body
        return 200, ""

    monkeypatch.setattr(client, "_post", fake_post)
    await client.select_input(6, 6)  # HDMI3
    assert sent["path"] == "/roap/api/command"
    assert "<session>7</session>" in sent["body"]
    assert "<type>ChangeInputSource</type>" in sent["body"]
    assert "<inputSourceType>6</inputSourceType>" in sent["body"]
    assert "<inputSourceIdx>6</inputSourceIdx>" in sent["body"]


@pytest.mark.asyncio
async def test_launch_app_escapes_and_builds_command(monkeypatch) -> None:
    client = _client()
    client._session_id = "7"
    sent: dict[str, str] = {}

    async def fake_post(path, body):
        sent["body"] = body
        return 200, ""

    monkeypatch.setattr(client, "_post", fake_post)
    await client.launch_app("auid1", "News & Co")
    assert "<type>AppExecute</type>" in sent["body"]
    assert "<auid>auid1</auid>" in sent["body"]
    assert "<appname>News &amp; Co</appname>" in sent["body"]


@pytest.mark.asyncio
async def test_terminate_app_builds_command(monkeypatch) -> None:
    client = _client()
    client._session_id = "7"
    sent: dict[str, str] = {}

    async def fake_post(path, body):
        sent["body"] = body
        return 200, ""

    monkeypatch.setattr(client, "_post", fake_post)
    await client.terminate_app("au&id")
    assert "<type>AppTerminate</type>" in sent["body"]
    assert "<auid>au&amp;id</auid>" in sent["body"]


# --------------------------------------------------------- key resolution --
def test_resolve_key_by_name() -> None:
    from custom_components.lg_netcast_plus.api import resolve_key

    assert resolve_key("POWER") == 1
    assert resolve_key("power") == 1
    assert resolve_key("home menu") == 21  # spaces -> underscores
    assert resolve_key("channel-up") == 27  # dashes -> underscores
    assert resolve_key("  ok  ") == 20  # trimmed


def test_resolve_key_numeric_and_unknown() -> None:
    from custom_components.lg_netcast_plus.api import resolve_key

    assert resolve_key("412") == 412  # raw code passes through
    assert resolve_key("NOT_A_KEY") is None


def test_key_table_matches_named_constants() -> None:
    from custom_components.lg_netcast_plus.api import (
        KEY_CHANNEL_UP,
        KEY_MUTE,
        KEY_PLAY,
        KEYS,
    )

    assert KEY_MUTE == KEYS["MUTE_TOGGLE"] == 26
    assert KEY_PLAY == KEYS["PLAY"] == 33
    assert KEY_CHANNEL_UP == KEYS["CHANNEL_UP"] == 27
    assert len(KEYS) == 64


# --------------------------------------------------- channel / image data --
@pytest.mark.asyncio
async def test_get_current_input_parses_channel(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"
    xml = (
        "<envelope><data>"
        "<chtype>terrestrial</chtype><displayMajor>11</displayMajor>"
        "<chname>Das Erste</chname><progName>Tagesschau</progName>"
        "<inputSourceName>Antenne</inputSourceName>"
        "<inputSourceType>0</inputSourceType><labelName></labelName>"
        "<inputSourceIdx>0</inputSourceIdx>"
        "</data></envelope>"
    )

    async def fake_get(path):
        return 200, xml

    monkeypatch.setattr(client, "_get", fake_get)
    current = await client.get_current_input()
    assert current["chname"] == "Das Erste"
    assert current["progname"] == "Tagesschau"
    assert current["major"] == 11
    assert current["name"] == "Antenne"


@pytest.mark.asyncio
async def test_get_screen_image_returns_bytes(monkeypatch) -> None:
    client = _client()
    client._session_id = "1"
    jpeg = b"\xff\xd8\xff\xe0JFIF-data"

    async def fake_get_raw(path):
        assert "screen_image" in path
        return 200, jpeg

    monkeypatch.setattr(client, "_get_raw", fake_get_raw)
    assert await client.get_screen_image() == jpeg
