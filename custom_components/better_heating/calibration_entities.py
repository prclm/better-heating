"""Shared calibration entity identity and lifecycle."""

from homeassistant.helpers import area_registry
from homeassistant.helpers.entity import Entity

from .const import DOMAIN


def calibration_groups(hass, entry):
    """Enumerate the current zone-area measurement groups."""
    model = entry.options.get("model", entry.data.get("model"))
    if not model:
        return []
    areas = area_registry.async_get(hass)
    return [
        (zone["id"], area_id, getattr(areas.async_get_area(area_id), "name", area_id), category)
        for zone in model["zones"]
        for area_id in dict.fromkeys(zone.get("area_ids", []))
        for category in ("temperature", "humidity")
    ]


def unique_id(entry_id, zone, area, category, kind):
    return f"{entry_id}:calibration:{zone}:{area}:{category}:{kind}"


class CalibrationEntity(Entity):
    """Entity owned by a heating-zone device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager, entry_id, zone, area, area_name, category, kind):
        self.manager = manager
        self.entry_id = entry_id
        self.zone = zone
        self.area = area
        self.category = category
        self._attr_unique_id = unique_id(entry_id, zone, area, category, kind)
        self._attr_name = f"{area_name} {category} {'last calibration' if kind == 'last' else 'calibration interval'}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"{entry_id}-zones-{zone}")},
        }

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.add_listener(self.async_write_ha_state))

    @property
    def calibration_group(self):
        return self.manager.group(self.entry_id, self.zone, self.area, self.category)
