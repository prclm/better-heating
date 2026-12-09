"""Configurable calibration interval entities."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.helpers.entity import EntityCategory

from .calibration_entities import CalibrationEntity, calibration_groups
from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN]["calibration"]
    async_add_entities(
        CalibrationInterval(manager, entry.entry_id, zone, area, area_name, category)
        for zone, area, area_name, category in calibration_groups(hass, entry)
    )


class CalibrationInterval(CalibrationEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 3650
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "d"
    _attr_mode = NumberMode.BOX

    def __init__(self, manager, entry_id, zone, area, area_name, category):
        super().__init__(manager, entry_id, zone, area, area_name, category, "interval")

    @property
    def native_value(self):
        return self.calibration_group.get("interval", 365)

    async def async_set_native_value(self, value):
        await self.manager.set_interval(self.entry_id, self.zone, self.area, self.category, value)
