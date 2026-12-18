"""Config flow for LG NetCast Plus."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_HOST
import voluptuous as vol

from .api import LgNetcastAuthError, LgNetcastClient, LgNetcastError, create_session
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class LgNetcastPlusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Two-step flow: host -> show pairing key -> enter code."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host, then make the TV display its pairing code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST]
            # Dedicated session so the TV gets a fresh connection and actually
            # shows the pairing code on screen (see api.create_session()).
            session = create_session()
            client = LgNetcastClient(host, "", session)
            try:
                await client.display_pair_key()
            except LgNetcastError:
                errors["base"] = "cannot_connect"
            else:
                self._host = host
                return await self.async_step_pair()
            finally:
                await session.close()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST): str}),
            errors=errors,
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Exchange the on-screen code for a session and create the entry."""
        assert self._host is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_ACCESS_TOKEN]
            session = create_session()
            client = LgNetcastClient(self._host, token, session)
            try:
                await client.authenticate(token)
                uuid = await client.get_device_uuid()
            except LgNetcastAuthError:
                errors["base"] = "invalid_auth"
            except LgNetcastError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(uuid or self._host)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="LG NetCast TV",
                    data={CONF_HOST: self._host, CONF_ACCESS_TOKEN: token},
                )
            finally:
                await session.close()

        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({vol.Required(CONF_ACCESS_TOKEN): str}),
            errors=errors,
        )
