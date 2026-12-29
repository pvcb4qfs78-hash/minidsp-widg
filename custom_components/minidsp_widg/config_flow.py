"""Setup from the Home Assistant UI."""

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .client import UnsupportedModelError, WidgClient, WidgError
from .const import DOMAIN
from .discovery import async_discover


class WidgConfigFlow(ConfigFlow, domain=DOMAIN):
    """Find the WI-DG or ask for its address, and check it."""

    _found: dict[str, str]
    _placeholders: dict[str, str] | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Search for WI-DGs, then ask which one to add."""
        configured = {entry.data[CONF_HOST] for entry in self._async_current_entries()}
        result = await async_discover(self.hass)
        self._found = {
            host: name for host, name in result.found.items() if host not in configured
        }
        self._placeholders = {
            "checked": str(result.checked),
            "own": ", ".join(result.own) or "-",
            "configured": ", ".join(configured & result.found.keys()) or "-",
        }
        return await self._async_ask_host("pick" if self._found else "manual", None)

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a WI-DG that was found, or type another address."""
        return await self._async_ask_host("pick", user_input)

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Type an address because nothing was found."""
        return await self._async_ask_host("manual", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of a WI-DG."""
        return await self._async_ask_host("reconfigure", user_input)

    async def _async_ask_host(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        host = ""
        field: Any = str
        if step_id == "pick":
            host = next(iter(self._found))
            field = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(
                            value=ip, label=f"{name} ({ip})" if name else ip
                        )
                        for ip, name in self._found.items()
                    ],
                    custom_value=True,
                )
            )
        elif step_id == "reconfigure":
            host = self._get_reconfigure_entry().data[CONF_HOST]
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            data = {CONF_HOST: host}
            self._async_abort_entries_match(data)
            try:
                await WidgClient(host).identify()
            except UnsupportedModelError:
                errors["base"] = "unsupported_model"
            except WidgError:
                errors["base"] = "cannot_connect"
            else:
                if step_id == "reconfigure":
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data=data
                    )
                return self.async_create_entry(title="miniDSP 2x4 HD", data=data)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=host): field}),
            errors=errors,
            description_placeholders=self._placeholders,
        )
