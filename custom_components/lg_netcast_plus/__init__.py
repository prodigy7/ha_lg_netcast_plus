"""The LG NetCast Plus integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_HOST, Platform
from homeassistant.core import HomeAssistant

from .api import LgNetcastClient, create_session
from .coordinator import LgNetcastCoordinator

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER, Platform.REMOTE]

type LgNetcastConfigEntry = ConfigEntry[LgNetcastCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: LgNetcastConfigEntry) -> bool:
    """Set up LG NetCast Plus from a config entry."""
    # A dedicated session (fresh connection per request) — see create_session().
    session = create_session()
    entry.async_on_unload(session.close)

    client = LgNetcastClient(
        entry.data[CONF_HOST],
        entry.data[CONF_ACCESS_TOKEN],
        session,
    )
    coordinator = LgNetcastCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LgNetcastConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
