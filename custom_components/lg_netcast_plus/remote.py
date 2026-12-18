"""Remote entity for LG NetCast Plus: sends any key of the remote control."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
import logging
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import LgNetcastConfigEntry
from .api import KEY_POWER, LgNetcastError, resolve_key
from .const import DOMAIN
from .coordinator import LgNetcastCoordinator

_LOGGER = logging.getLogger(__name__)


def _terminate_auid(cmd: str) -> str | None:
    """Parse a "terminate_app:<auid>" command.

    Returns the auid (possibly an empty string if none was given) for a
    terminate command, or None if this is an ordinary key command.
    """
    text = cmd.strip()
    low = text.lower()
    for prefix in ("terminate_app", "app_terminate"):
        if low == prefix or low.startswith((prefix + ":", prefix + " ")):
            return text[len(prefix) :].lstrip(": ").strip()
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LgNetcastConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the remote from a config entry."""
    async_add_entities([LgNetcastRemote(entry.runtime_data, entry)])


class LgNetcastRemote(CoordinatorEntity[LgNetcastCoordinator], RemoteEntity):
    """Sends remote-control key presses to the TV.

    Commands are key names from api.KEYS (case-insensitive, e.g. "up",
    "ok", "home menu", "back", "play", "channel up") or raw numeric codes.
    """

    _attr_has_entity_name = True
    _attr_name = "Remote"

    def __init__(
        self, coordinator: LgNetcastCoordinator, entry: LgNetcastConfigEntry
    ) -> None:
        super().__init__(coordinator)
        base = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{base}_remote"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, base)},
            manufacturer="LG",
            name="LG NetCast TV",
        )

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        """The TV is reachable (i.e. on)."""
        return bool((self.coordinator.data or {}).get("available"))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send the power key (NetCast cannot be powered on over the network)."""
        try:
            await self.coordinator.client.send_key(KEY_POWER)
        except LgNetcastError as err:
            _LOGGER.warning("Could not send power key: %s", err)
        await self.coordinator.async_request_refresh()

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send one or more key presses, with optional repeats and delay."""
        num_repeats = kwargs.get(ATTR_NUM_REPEATS, 1)
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)

        commands = list(command)
        for _ in range(num_repeats):
            for index, cmd in enumerate(commands):
                auid = _terminate_auid(cmd)
                if auid is not None:
                    # Special command: close a running app, e.g.
                    # "terminate_app:0" (AppTerminate rather than a key).
                    if not auid:
                        _LOGGER.warning("terminate_app needs an auid: %s", cmd)
                        continue
                    try:
                        await self.coordinator.client.terminate_app(auid)
                    except LgNetcastError as err:
                        _LOGGER.warning("Could not terminate app %s: %s", auid, err)
                        return
                    if delay and index < len(commands) - 1:
                        await asyncio.sleep(delay)
                    continue
                code = resolve_key(cmd)
                if code is None:
                    _LOGGER.warning("Unknown remote command: %s", cmd)
                    continue
                try:
                    await self.coordinator.client.send_key(code)
                except LgNetcastError as err:
                    _LOGGER.warning("Could not send command %s: %s", cmd, err)
                    return
                # Delay between keys, but not after the very last one.
                if delay and index < len(commands) - 1:
                    await asyncio.sleep(delay)

        await self.coordinator.async_request_refresh()
