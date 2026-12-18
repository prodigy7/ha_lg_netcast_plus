# CLAUDE.md — project brief for AI assistants

Home Assistant **custom integration** for LG NetCast TVs (NetCast 3.0/4.0,
~2012–2014), distributed via HACS. Domain: `lg_netcast_plus`. Developed and
tested against an LG 47LA6608-ZA (firmware V04.28.17).

## What it does

A `media_player` entity and a `remote` entity. Beyond the built-in `lg_netcast`
integration it adds:

- **Labelled input selection** (from `inputsrc_list`, e.g. HDMI3 "Amazon FireTV")
- **App launch** (from `applist_get` + `AppExecute`)

The media_player's `source` list holds inputs first, then apps; it also exposes
volume step/mute, play/pause/stop, next/previous (channel up/down), power-off,
the live screen as its entity picture (`screen_image`, fetched on demand), and
channel/programme metadata from `cur_channel` when on a TV tuner.
The `remote` entity sends any key from `api.KEYS` via `HandleKeyInput`
(full remote control). State is obtained by **polling** (the TV has no usable
event-pull channel — see PROTOCOL.md). NetCast cannot be powered on over the
network, so there is no turn-on.

## Scope / design rules

- **Local only.** Plain HTTP on port 8080, no cloud. `iot_class: local_polling`.
- **Read queries are safe to poll; commands change TV state.** Keep the two
  cleanly separated in `api.py`.
- Parse the TV's XML **leniently** (regex helpers in `api.py`) — the device's
  responses are not strict XML.
- When the TV is unreachable, report the player `off` and **keep** the cached
  input/app lists; do not go unavailable.
- Don't add features that need the uncracked app-to-app handshake (event push,
  speaker-output switching). Document such limits in PROTOCOL.md instead.

## Protocol

See [PROTOCOL.md](PROTOCOL.md) for endpoints, pairing, commands and queries.
Do **not** commit the pairing session token, any TV IP that identifies a private
home, or decrypted firmware / LG keys.

## Checks before committing

Run everything CI runs (see [DEVELOPMENT.md](DEVELOPMENT.md)):

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
# mypy runs on the Home-Assistant-free logic module only (see test.yaml).
.venv/bin/mypy custom_components/lg_netcast_plus/api.py --ignore-missing-imports --check-untyped-defs
# Tests need no Home Assistant install (tests/conftest.py loads api.py alone).
.venv/bin/pytest tests/ -v
```

## Commit / release

- Commit identity for AI changes:
  `git -c user.name="Manuel Bernhardt (AI)" -c user.email="manuel.bernhardt+ai@nerdingham.de"`.
- Push only when the user asks. Releases/PRs are created by the user in the browser.
