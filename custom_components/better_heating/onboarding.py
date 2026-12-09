"""Discover Home Assistant sources for heating-system onboarding."""

import re

from homeassistant.helpers import area_registry, device_registry, entity_registry

from .bsb_lan_presets import PARAMETER_IDS


_BSB_PARAMETER_RE = re.compile(r"(?<!\d)(\d{3,5})(?!\d)")
_BSB_MARKERS = ("bsb-lan", "bsblan")


def _contains_bsb_parameter(value):
    """Return whether text contains a parameter number from the BSB-LAN catalog."""
    return any(int(match.group(1)) in PARAMETER_IDS for match in _BSB_PARAMETER_RE.finditer(value or ""))


def _device_identifies_bsblan(device):
    """Recognize BSB-LAN MQTT device metadata without matching generic MQTT devices."""
    identity = " ".join(
        (
            getattr(device, "name", "") or "",
            getattr(device, "manufacturer", "") or "",
            getattr(device, "model", "") or "",
            *(str(value) for _, value in getattr(device, "identifiers", ())),
        )
    ).casefold()
    return any(marker in identity for marker in _BSB_MARKERS)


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
        area_id = entity.area_id or (getattr(device, "area_id", None) if device else None)
        source = {
            "entity_id": entity.entity_id,
            "name": entity.name or entity.original_name or entity.entity_id,
            "integration": entity.platform,
            "disabled": entity.disabled_by is not None,
            "device_id": entity.device_id,
        }
        if area_id in areas:
            areas[area_id]["sources"].append(source)
        else:
            unassigned.append(source)
    for area in areas.values():
        area["sources"].sort(key=lambda source: source["name"].casefold())
    return sorted(areas.values(), key=lambda area: area["name"].casefold()), unassigned


def discover_zone_devices(hass, area_ids):
    """Find supported devices associated with selected areas."""
    areas, _ = discover_areas(hass)
    registry = device_registry.async_get(hass)
    devices = {}
    for area in areas:
        if area["id"] not in area_ids:
            continue
        for source in area["sources"]:
            device_id = source["device_id"]
            if not device_id:
                continue
            device = registry.async_get(device_id)
            if not device:
                continue
            item = devices.setdefault(device_id, {
                "id": device_id,
                "name": device.name_by_user or device.name or device_id,
                "integrations": set(),
                "areas": set(),
            })
            item["integrations"].add(source["integration"])
            item["areas"].add(area["name"])
    return [
        {
            "id": item["id"],
            "name": f'{item["name"]} ({", ".join(sorted(item["integrations"]))}; {", ".join(sorted(item["areas"]))})',
        }
        for item in sorted(devices.values(), key=lambda device: device["name"].casefold())
    ]


def discover_entities(hass):
    """Return entity metadata for selection and display without fetching measurements."""
    devices = device_registry.async_get(hass)
    result = []
    for entity in entity_registry.async_get(hass).entities.values():
        state = hass.states.get(entity.entity_id)
        device = devices.async_get(entity.device_id) if entity.device_id else None
        domain = entity.domain
        result.append({
            "entity_id": entity.entity_id,
            "name": entity.name or entity.original_name or entity.entity_id,
            "device_id": entity.device_id,
            "area_id": entity.area_id or (getattr(device, "area_id", None) if device else None),
            "platform": entity.platform,
            "domain": entity.domain,
            "device_class": (
                state.attributes.get("device_class") if state else
                getattr(entity, "device_class", None) or getattr(entity, "original_device_class", None)
            ),
            "has_current_temperature": bool(
                state and domain == "climate"
                and state.attributes.get("current_temperature") is not None
            ),
            "has_current_humidity": bool(
                state and domain == "climate"
                and state.attributes.get("current_humidity") is not None
            ),
            "has_weather_temperature": bool(
                state and domain == "weather"
                and state.attributes.get("temperature") is not None
            ),
            "has_weather_humidity": bool(
                state and domain == "weather"
                and state.attributes.get("humidity") is not None
            ),
            "unique_id": getattr(entity, "unique_id", None) or "",
            "disabled": entity.disabled_by is not None,
        })
    known = {entity["entity_id"] for entity in result}
    for state in hass.states.async_all():
        if state.entity_id in known:
            continue
        domain = state.entity_id.split(".", 1)[0]
        result.append({
            "entity_id": state.entity_id,
            "name": state.name,
            "device_id": None,
            "area_id": None,
            "platform": "",
            "domain": domain,
            "device_class": state.attributes.get("device_class"),
            "has_current_temperature": bool(
                domain == "climate"
                and state.attributes.get("current_temperature") is not None
            ),
            "has_current_humidity": bool(
                domain == "climate"
                and state.attributes.get("current_humidity") is not None
            ),
            "has_weather_temperature": bool(
                domain == "weather"
                and state.attributes.get("temperature") is not None
            ),
            "has_weather_humidity": bool(
                domain == "weather"
                and state.attributes.get("humidity") is not None
            ),
            "unique_id": "",
            "disabled": False,
        })
    return result


def discover_bsblan(hass):
    """Find BSB-LAN Core devices and identifiable BSB-LAN MQTT devices."""
    registry = device_registry.async_get(hass)
    controllers = []
    circuits = []
    controller_ids = set()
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
                        "name": f'{entry.title}: {device.name_by_user or device.name or f"Heating circuit {match.group(2)}"} (Core)',
                        "entry_id": entry.entry_id,
                        "source_type": "core",
                    })
                elif not identifier.endswith("-water-heater"):
                    controller_ids.add(device.id)
                    controllers.append({
                        "id": device.id,
                        "name": f'{entry.title}: {device.name_by_user or device.name or "BSB-LAN controller"} (Core)',
                        "entry_id": entry.entry_id,
                        "source_type": "core",
                    })
    entities = entity_registry.async_get(hass).entities.values()
    mqtt_devices = {}
    for entity in entities:
        if entity.platform != "mqtt":
            continue
        parameter_match = _contains_bsb_parameter(
            " ".join((
                getattr(entity, "unique_id", ""),
                entity.entity_id,
                getattr(entity, "name", "") or "",
            ))
        )
        device = registry.async_get(entity.device_id) if entity.device_id else None
        if not parameter_match and not (device and _device_identifies_bsblan(device)):
            continue
        if device and device.id in controller_ids:
            continue
        if not device:
            continue
        mqtt_devices[device.id] = device
    for device in mqtt_devices.values():
        controllers.append({
            "id": device.id,
            "name": f'{device.name_by_user or device.name or "BSB-LAN controller"} (MQTT)',
            "entry_id": "",
            "source_type": "mqtt",
        })
    return controllers, circuits
