"""Discover Home Assistant sources for heating-system onboarding."""

import re

from homeassistant.helpers import area_registry, device_registry, entity_registry


def discover_areas(hass):
    """Return areas and supported source entities, including unassigned sources."""
    areas = {
        area.id: {"id": area.id, "name": area.name, "sources": []}
        for area in area_registry.async_get(hass).async_list_areas()
    }
    devices = device_registry.async_get(hass)
    unassigned = []
    for entity in entity_registry.async_get(hass).entities.values():
        if not (
            (entity.platform == "better_thermostat" and entity.domain == "climate")
            or entity.platform == "thermal_comfort"
        ):
            continue
        device = devices.async_get(entity.device_id) if entity.device_id else None
        area_id = entity.area_id or (device.area_id if device else None)
        source = {
            "entity_id": entity.entity_id,
            "name": entity.name or entity.original_name or entity.entity_id,
            "integration": entity.platform,
            "disabled": entity.disabled_by is not None,
        }
        if area_id in areas:
            areas[area_id]["sources"].append(source)
        else:
            unassigned.append(source)
    for area in areas.values():
        area["sources"].sort(key=lambda source: source["name"].casefold())
    return sorted(areas.values(), key=lambda area: area["name"].casefold()), unassigned


def discover_bsblan(hass):
    """Find BSB-LAN controllers and circuit devices in the device registry."""
    registry = device_registry.async_get(hass)
    controllers = []
    circuits = []
    for entry in hass.config_entries.async_entries("bsblan"):
        devices = list(device_registry.async_entries_for_config_entry(registry, entry.entry_id))
        devices += list(device_registry.async_child_entries_for_config_entry(registry, entry.entry_id))
        for device in devices:
            for domain, identifier in device.identifiers:
                if domain != "bsblan":
                    continue
                match = re.fullmatch(r"(.+)-circuit-(\d+)", identifier)
                if match:
                    circuits.append({
                        "id": device.id,
                        "name": f'{entry.title}: {device.name_by_user or device.name or f"Heating circuit {match.group(2)}"}',
                        "entry_id": entry.entry_id,
                    })
                elif not identifier.endswith("-water-heater"):
                    controllers.append({
                        "id": device.id,
                        "name": f'{entry.title}: {device.name_by_user or device.name or "BSB-LAN controller"}',
                        "entry_id": entry.entry_id,
                    })
    return controllers, circuits
