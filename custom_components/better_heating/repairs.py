"""Confirmed fixes for supported system health issues."""

import probatio

from homeassistant.components.repairs import RepairsFlow
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import DOMAIN


async def async_create_fix_flow(hass, issue_id, data):
    """Create a repair flow for a currently actionable health issue."""
    if not data or data.get("warning_id") != issue_id or not isinstance(data.get("entry_id"), str):
        raise HomeAssistantError("Invalid system health repair")
    return AreaSensorRepair(data["entry_id"], issue_id)


class AreaSensorRepair(RepairsFlow):
    """Allow a user to explicitly choose a missing Home Assistant area sensor."""

    def __init__(self, entry_id, warning_id):
        self.entry_id = entry_id
        self.warning_id = warning_id

    async def async_step_init(self, user_input=None):
        health = self.hass.data[DOMAIN]["health"]
        health.refresh()
        warning = next(
            (item for item in health.warnings.get(self.entry_id, []) if item["id"] == self.warning_id),
            None,
        )
        fix = warning.get("fix") if warning else None
        if not fix:
            return self.async_abort(reason="not_available")
        errors = {}
        if user_input is not None:
            try:
                health.apply_area_sensor(self.entry_id, self.warning_id, user_input["entity_id"])
            except ValueError:
                errors["base"] = "not_available"
            else:
                return self.async_create_entry(data={})
        options = [
            {"value": item["entity_id"], "label": f'{item["name"]} ({item["entity_id"]})'}
            for item in fix["candidates"]
        ]
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema({
                probatio.Required("entity_id"): SelectSelector(SelectSelectorConfig(options=options)),
            }),
            description_placeholders={"message": warning["message"]},
            errors=errors,
        )
