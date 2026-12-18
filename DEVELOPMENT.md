# Development

## Project layout

```
custom_components/lg_netcast_plus/
├── __init__.py       # setup/teardown, wires the coordinator to the entry
├── api.py            # LgNetcastClient: async aiohttp ROAP/UDAP client
├── config_flow.py    # two-step pairing flow (host → on-screen code)
├── const.py          # DOMAIN
├── coordinator.py    # DataUpdateCoordinator, 10 s polling
├── diagnostics.py    # config-entry diagnostics (token redacted)
├── media_player.py   # the media_player entity (inputs + apps + volume)
├── manifest.json
├── strings.json
└── translations/     # de.json, en.json
```

The wire protocol is documented in [PROTOCOL.md](PROTOCOL.md).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
```

## Checks (same as CI)

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy custom_components/lg_netcast_plus/api.py --ignore-missing-imports --check-untyped-defs
.venv/bin/pytest tests/ -v
```

The tests and `mypy` target only `api.py`, the pure ROAP/UDAP logic — no
Home Assistant install is needed (`tests/conftest.py` loads `api.py` in
isolation). The thin HA-glue modules are validated by **hassfest** instead;
this keeps the test run fast and free of Home Assistant version drift.

Two GitHub Actions run on every push / PR:

- `validate.yaml` — Home Assistant **hassfest** and **HACS** validation (plus a daily cron).
- `test.yaml` — ruff, mypy, pytest.

## Notes

- State is obtained by **polling** (see PROTOCOL.md "State changes / events").
- The input and app lists are fetched lazily and cached across power cycles, so
  turning the TV off does not clear the source list.
