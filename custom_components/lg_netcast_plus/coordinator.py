"""Polling coordinator for LG NetCast Plus.

The TV has no usable event push (see the project notes), so dynamic state
is polled every few seconds. The input and app lists change rarely and are
fetched lazily and then cached until the integration reloads.
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .api import LgNetcastClient, LgNetcastError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
SCAN_INTERVAL = timedelta(seconds=10)


class LgNetcastCoordinator(DataUpdateCoordinator[dict]):
    """Polls current input + volume; caches the input and app lists."""

    def __init__(self, hass: HomeAssistant, client: LgNetcastClient) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self.inputs: list[dict] = []
        self.apps: list[dict] = []

    async def _async_update_data(self) -> dict:
        try:
            # Load the (rarely changing) lists once the TV is first reachable.
            if not self.inputs:
                self.inputs = await self.client.get_inputs()
            if not self.apps:
                self.apps = await self.client.get_apps()
            current = await self.client.get_current_input()
            volume = await self.client.get_volume()
        except LgNetcastError as err:
            # Unreachable usually means the TV is off. Report OFF rather than
            # unavailable, and keep the cached lists for the next power-on.
            _LOGGER.debug("TV not reachable, assuming off: %s", err)
            return {"available": False}
        return {"available": True, "current": current, "volume": volume}
