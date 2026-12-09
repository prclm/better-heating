"""Read-only last-calibration entities."""

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.entity import EntityCategory

from .calibration_entities import CalibrationEntity, calibration_groups
from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN]["calibration"]
    async_add_entities(
        CalibrationLastSensor(manager, entry.entry_id, zone, area, area_name, category)
        for zone, area, area_name, category in calibration_groups(hass, entry)
    )


class CalibrationLastSensor(CalibrationEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager, entry_id, zone, area, area_name, category):
        super().__init__(manager, entry_id, zone, area, area_name, category, "last")

    @property
    def native_value(self):
        value = self.calibration_group.get("last")
        return datetime.fromisoformat(value) if value else None
