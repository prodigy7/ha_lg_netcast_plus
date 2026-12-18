"""Make the api module importable without Home Assistant installed.

The unit tests exercise only ``api.py`` (pure ROAP/UDAP logic, no Home
Assistant imports). Importing it the normal way would run the package
``__init__.py``, which pulls in ``homeassistant``; to keep the test run
light and deterministic (no heavy, version-drifting HA install in CI) we
load ``api.py`` directly and register it under its package path before any
test imports it.
"""

import importlib.util
import pathlib
import sys
import types

_root = pathlib.Path("custom_components/lg_netcast_plus").resolve()

_pkg = types.ModuleType("custom_components")
_pkg.__path__ = []  # namespace-style, so the real __init__ never runs
sys.modules["custom_components"] = _pkg

_sub = types.ModuleType("custom_components.lg_netcast_plus")
_sub.__path__ = [str(_root)]
sys.modules["custom_components.lg_netcast_plus"] = _sub

_spec = importlib.util.spec_from_file_location(
    "custom_components.lg_netcast_plus.api", _root / "api.py"
)
assert _spec and _spec.loader
_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_api)
sys.modules["custom_components.lg_netcast_plus.api"] = _api
