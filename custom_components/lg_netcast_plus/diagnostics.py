"""Diagnostics support for LG NetCast Plus."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant

from . import LgNetcastConfigEntry

TO_REDACT = {CONF_ACCESS_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LgNetcastConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry (pairing token redacted)."""
    coordinator = entry.runtime_data
    data = {k: v for k, v in entry.data.items() if k not in TO_REDACT}
    return {
        "entry_data": data,
        "available": (coordinator.data or {}).get("available"),
        "inputs": coordinator.inputs,
        "apps": [{"auid": a["auid"], "name": a["name"]} for a in coordinator.apps],
        "state": coordinator.data,
    }
