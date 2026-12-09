"""Set up Better Heating systems and their virtual devices."""

import asyncio
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .const import DOMAIN, PANEL_STATIC_URL, PANEL_URL_PATH
from .onboarding import discover_areas, discover_bsblan, discover_entities

FRONTEND_DIR = Path(__file__).parent / "frontend"
STATIC_REGISTERED = f"{DOMAIN}_static_registered"
REGISTERED = f"{DOMAIN}_websocket_registered"


def _model(entry):
    return entry.options.get("model", entry.data.get("model"))


def _sync_devices(hass, entry):
    """Create, update and remove only this integration's virtual devices."""
    registry = dr.async_get(hass)
    model = _model(entry)
    expected = {(DOMAIN, entry.entry_id)}
    registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=model["name"] if model else entry.title,
        manufacturer="Better Heating",
        model="Installation",
    )
    if model:
        for category, label in (
            ("generators", "Generator"),
            ("circuits", "Heating circuit"),
            ("zones", "Heating zone"),
        ):
            for item in model[category]:
                identifier = (DOMAIN, f'{entry.entry_id}-{category}-{item["id"]}')
                expected.add(identifier)
                registry.async_get_or_create(
                    config_entry_id=entry.entry_id,
                    identifiers={identifier},
                    name=item["name"],
                    manufacturer="Better Heating",
                    model=label,
                )
    prefix = f"{entry.entry_id}-"
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        owned = {
            identifier for identifier in device.identifiers
            if identifier[0] == DOMAIN and identifier[1].startswith(prefix)
        }
        if owned and not owned & expected:
            registry.async_remove_device(device.id)


async def _async_options_updated(hass, entry):
    _sync_devices(hass, entry)
    model = _model(entry)
    if model and entry.title != model["name"]:
        hass.config_entries.async_update_entry(entry, title=model["name"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/systems"})
@websocket_api.async_response
async def websocket_systems(hass, connection, msg):
    """Return saved structures and currently discoverable sources."""
    areas, unassigned = discover_areas(hass)
    controllers, circuits = discover_bsblan(hass)
    entries = hass.config_entries.async_entries(DOMAIN)
    devices = set()
    zone_devices = set()
    entity_ids = set()
    for entry in entries:
        model = _model(entry)
        if not model:
            continue
        devices.update(item["source"] for item in model["generators"] + model["circuits"] if item.get("source"))
        bsb_lan = model.get("bsb_lan", {})
        if bsb_lan.get("controller_id"):
            devices.add(bsb_lan["controller_id"])
        for zone in model["zones"]:
            devices.update(zone.get("device_ids", []))
            zone_devices.update(zone.get("device_ids", []))
            entity_ids.update(zone.get("source_entity_ids", []))
            for value in zone.get("entities", {}).values():
                entity_ids.update(value if isinstance(value, list) else [value])
        for value in model.get("outdoor", {}).values():
            entity_ids.update(value if isinstance(value, list) else [value])
    connection.send_result(msg["id"], {
        "systems": [
            {"entry_id": entry.entry_id, "title": entry.title, "model": _model(entry)}
            for entry in entries
        ],
        "areas": areas,
        "unassigned_sources": unassigned,
        "controllers": controllers,
        "circuits": circuits,
        "zone_devices": [
            {"id": device.id, "name": device.name_by_user or device.name or device.id}
            for device_id in sorted(zone_devices)
            if (device := dr.async_get(hass).async_get(device_id)) is not None
        ],
        "entities": [
            entity for entity in discover_entities(hass)
            if entity["device_id"] in devices or entity["entity_id"] in entity_ids
        ],
    })


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one system and share the sidebar with other entries."""
    runtime = hass.data.setdefault(DOMAIN, {"entries": set(), "lock": asyncio.Lock()})
    async with runtime["lock"]:
        if not hass.data.get(STATIC_REGISTERED):
            await hass.http.async_register_static_paths(
                [StaticPathConfig(PANEL_STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
            )
            hass.data[STATIC_REGISTERED] = True
        if not hass.data.get(REGISTERED):
            websocket_api.async_register_command(hass, websocket_systems)
            hass.data[REGISTERED] = True
        if not runtime["entries"]:
            integration = await async_get_integration(hass, DOMAIN)
            await panel_custom.async_register_panel(
                hass,
                frontend_url_path=PANEL_URL_PATH,
                webcomponent_name="better-heating-panel",
                sidebar_title="Better Heating",
                sidebar_icon="mdi:radiator",
                module_url=f"{PANEL_STATIC_URL}/panel.js?v={integration.version}",
            )
        _sync_devices(hass, entry)
        entry.async_on_unload(entry.add_update_listener(_async_options_updated))
        runtime["entries"].add(entry.entry_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove the shared panel only after the last system unloads."""
    runtime = hass.data[DOMAIN]
    async with runtime["lock"]:
        runtime["entries"].discard(entry.entry_id)
        if not runtime["entries"]:
            frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove any selection left by the earlier onboarding prototype."""
    await Store(hass, 1, f"{DOMAIN}.onboarding.{entry.entry_id}").async_remove()
