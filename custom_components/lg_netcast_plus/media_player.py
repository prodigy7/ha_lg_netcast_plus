"""Media player entity for LG NetCast Plus."""

from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import LgNetcastConfigEntry
from .api import (
    KEY_CHANNEL_DOWN,
    KEY_CHANNEL_UP,
    KEY_MUTE,
    KEY_PAUSE,
    KEY_PLAY,
    KEY_POWER,
    KEY_STOP,
    KEY_VOLUME_DOWN,
    KEY_VOLUME_UP,
    LgNetcastError,
)
from .const import DOMAIN
from .coordinator import LgNetcastCoordinator

_LOGGER = logging.getLogger(__name__)

APP_SUFFIX = " (App)"
# The TV reports the old input for a couple of seconds after switching, so show
# the chosen input optimistically and confirm it with a delayed poll.
OPTIMISTIC_SECONDS = 8.0
POST_COMMAND_REFRESH_DELAY = 3.0
# There is no absolute set-volume command on NetCast, so a slider target is
# reached by sending that many volume-up/down key presses. They need a little
# space or the TV drops some (measured: it registers every press at ~0.25 s).
VOLUME_STEP_PAUSE = 0.25


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LgNetcastConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the media player from a config entry."""
    async_add_entities([LgNetcastMediaPlayer(entry.runtime_data, entry)])


class LgNetcastMediaPlayer(CoordinatorEntity[LgNetcastCoordinator], MediaPlayerEntity):
    """An LG NetCast TV: input selection, app launch, volume, power off."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_media_image_remotely_accessible = False
    _attr_supported_features = (
        MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
    )

    def __init__(
        self, coordinator: LgNetcastCoordinator, entry: LgNetcastConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = entry.unique_id or entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            manufacturer="LG",
            name="LG NetCast TV",
        )
        # Optimistically chosen input, shown until the TV confirms it.
        self._optimistic_source: str | None = None
        self._optimistic_until = 0.0
        # Optimistic volume target while the key presses are catching up.
        self._optimistic_volume: float | None = None
        self._optimistic_volume_until = 0.0

    @callback
    def _handle_coordinator_update(self) -> None:
        # Drop the optimistic input once the TV reports it, or it expires.
        if self._optimistic_source is not None and (
            self._current_display() == self._optimistic_source
            or time.monotonic() >= self._optimistic_until
        ):
            self._optimistic_source = None
        # Drop the optimistic volume once the TV reaches it, or it expires.
        if self._optimistic_volume is not None:
            real = self._real_volume_level()
            if time.monotonic() >= self._optimistic_volume_until or (
                real is not None
                and abs(real - self._optimistic_volume) <= self._volume_step()
            ):
                self._optimistic_volume = None
        super()._handle_coordinator_update()

    # ------------------------------------------------------------------ #
    # Source map: display name -> ("input", (type, idx)) | ("app", (auid, name))
    # ------------------------------------------------------------------ #
    def _source_map(self) -> dict[str, tuple[str, tuple]]:
        sources: dict[str, tuple[str, tuple]] = {}
        for inp in self.coordinator.inputs:
            label = inp.get("label")
            display = f"{inp['name']} ({label})" if label else inp["name"]
            sources[display] = ("input", (inp["type"], inp["idx"]))
        taken = set(sources)
        for app in self.coordinator.apps:
            display = app["name"]
            if display in taken:
                display += APP_SUFFIX
            sources[display] = ("app", (app["auid"], app["name"]))
        return sources

    def _current_display(self) -> str | None:
        data = self.coordinator.data or {}
        current = data.get("current") or {}
        name = current.get("name")
        if not name:
            return None
        label = current.get("label")
        return f"{name} ({label})" if label else name

    # ------------------------------------------------------------------ #
    # State (read from the coordinator)
    # ------------------------------------------------------------------ #
    @property
    def available(self) -> bool:
        return True

    @property
    def state(self) -> MediaPlayerState:
        data = self.coordinator.data or {}
        return MediaPlayerState.ON if data.get("available") else MediaPlayerState.OFF

    @property
    def source_list(self) -> list[str]:
        return list(self._source_map())

    @property
    def source(self) -> str | None:
        if self._optimistic_source is not None:
            return self._optimistic_source
        return self._current_display()

    def _volume_max(self) -> int:
        volume = (self.coordinator.data or {}).get("volume") or {}
        return volume.get("max", 100) or 100

    def _volume_step(self) -> float:
        """One key press as a fraction of the slider (for match tolerance)."""
        return 1 / self._volume_max()

    def _real_volume_level(self) -> float | None:
        """The TV's reported volume, ignoring any optimistic target."""
        volume = (self.coordinator.data or {}).get("volume")
        if not volume:
            return None
        return volume["level"] / (volume.get("max", 100) or 100)

    @property
    def volume_level(self) -> float | None:
        if self._optimistic_volume is not None:
            return self._optimistic_volume
        return self._real_volume_level()

    @property
    def is_volume_muted(self) -> bool | None:
        data = self.coordinator.data or {}
        volume = data.get("volume")
        if not volume:
            return None
        return volume["muted"]

    # -- Channel / programme metadata (only on a TV tuner input) -------- #
    def _current(self) -> dict:
        return (self.coordinator.data or {}).get("current") or {}

    @property
    def media_content_type(self) -> MediaType | None:
        current = self._current()
        if current.get("chname") or current.get("major", -1) > 0:
            return MediaType.CHANNEL
        return None

    @property
    def media_channel(self) -> str | None:
        current = self._current()
        if current.get("chname"):
            return current["chname"]
        major = current.get("major", -1)
        return str(major) if major > 0 else None

    @property
    def media_title(self) -> str | None:
        current = self._current()
        return current.get("progname") or current.get("chname") or None

    # -- Live screen image (fetched on demand, not polled) ------------- #
    @property
    def media_image_hash(self) -> str | None:
        """Refresh the thumbnail when the visible state changes."""
        if not (self.coordinator.data or {}).get("available"):
            return None
        return f"{self.source}:{self.volume_level}"

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        if not (self.coordinator.data or {}).get("available"):
            return None, None
        try:
            image = await self.coordinator.client.get_screen_image()
        except LgNetcastError:
            return None, None
        return image, "image/jpeg"

    # ------------------------------------------------------------------ #
    # Commands
    # ------------------------------------------------------------------ #
    async def _send_key(self, code: int) -> None:
        """Send one key; a switched-off / unreachable TV is a no-op.

        Every command ultimately goes through here, so pressing a button
        while the TV is off logs at debug and returns instead of raising.
        """
        try:
            await self.coordinator.client.send_key(code)
        except LgNetcastError as err:
            _LOGGER.debug("Key %s not sent (TV off/unreachable): %s", code, err)
            return
        await self.coordinator.async_request_refresh()

    async def async_select_source(self, source: str) -> None:
        target = self._source_map().get(source)
        if target is None:
            return
        kind, payload = target
        try:
            if kind == "input":
                # Show the chosen input at once; the TV lags a few seconds.
                self._optimistic_source = source
                self._optimistic_until = time.monotonic() + OPTIMISTIC_SECONDS
                self.async_write_ha_state()
                await self.coordinator.client.select_input(*payload)
            else:
                await self.coordinator.client.launch_app(*payload)
        except LgNetcastError as err:
            # TV off / unreachable: drop the optimistic value and give up.
            _LOGGER.debug("Source %r not selected (TV off?): %s", source, err)
            self._optimistic_source = None
            self.async_write_ha_state()
            return
        # Refresh once the switch has had time to take effect on the TV.
        await asyncio.sleep(POST_COMMAND_REFRESH_DELAY)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self) -> None:
        await self._send_key(KEY_POWER)

    async def async_volume_up(self) -> None:
        await self._send_key(KEY_VOLUME_UP)

    async def async_volume_down(self) -> None:
        await self._send_key(KEY_VOLUME_DOWN)

    async def async_set_volume_level(self, volume: float) -> None:
        """Reach an absolute slider level by stepping with volume keys.

        NetCast has no absolute set-volume command, so the difference to the
        target is sent as individual up/down presses. The target is shown
        optimistically so the slider does not snap back while stepping. A
        switched-off / unreachable TV is a no-op.
        """
        # Read the live level (the 10 s poll may be stale if the volume was
        # just changed on the remote); fall back to the coordinator's copy.
        try:
            vol: dict | None = await self.coordinator.client.get_volume()
        except LgNetcastError as err:
            _LOGGER.debug("Volume read failed (TV off/unreachable): %s", err)
            vol = (self.coordinator.data or {}).get("volume")
        if not vol:
            return
        vmax = int(vol.get("max", 100) or 100)
        current = int(vol["level"])
        target = max(0, min(vmax, round(volume * vmax)))
        delta = target - current
        if delta == 0:
            return
        key = KEY_VOLUME_UP if delta > 0 else KEY_VOLUME_DOWN
        steps = abs(delta)

        self._optimistic_volume = target / vmax
        self._optimistic_volume_until = time.monotonic() + OPTIMISTIC_SECONDS
        self.async_write_ha_state()

        try:
            for index in range(steps):
                await self.coordinator.client.send_key(key)
                if index < steps - 1:
                    await asyncio.sleep(VOLUME_STEP_PAUSE)
        except LgNetcastError as err:
            # TV went away mid-step: drop the optimistic value, let the poll win.
            _LOGGER.debug("Volume stepping interrupted (TV off/unreachable): %s", err)
            self._optimistic_volume = None
        await asyncio.sleep(POST_COMMAND_REFRESH_DELAY)
        await self.coordinator.async_request_refresh()

    async def async_mute_volume(self, mute: bool) -> None:
        await self._send_key(KEY_MUTE)

    async def async_media_play(self) -> None:
        await self._send_key(KEY_PLAY)

    async def async_media_pause(self) -> None:
        await self._send_key(KEY_PAUSE)

    async def async_media_stop(self) -> None:
        await self._send_key(KEY_STOP)

    async def async_media_next_track(self) -> None:
        """Channel up (the natural 'next' for a TV)."""
        await self._send_key(KEY_CHANNEL_UP)

    async def async_media_previous_track(self) -> None:
        """Channel down (the natural 'previous' for a TV)."""
        await self._send_key(KEY_CHANNEL_DOWN)
