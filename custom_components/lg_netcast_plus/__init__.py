"""The LG NetCast Plus integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LgNetcastClient
from .coordinator import LgNetcastCoordinator

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER]

type LgNetcastConfigEntry = ConfigEntry[LgNetcastCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: LgNetcastConfigEntry) -> bool:
    """Set up LG NetCast Plus from a config entry."""
    client = LgNetcastClient(
        entry.data[CONF_HOST],
        entry.data[CONF_ACCESS_TOKEN],
        async_get_clientsession(hass),
    )
    coordinator = LgNetcastCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LgNetcastConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
