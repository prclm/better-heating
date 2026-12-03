"""Config flow for Better Heating."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class BetterHeatingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create one local Better Heating installation."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the installation without asking for configuration yet."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Better Heating", data={})
        return self.async_show_form(step_id="user")
