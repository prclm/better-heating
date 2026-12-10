"""Set up Better Heating systems and their virtual devices."""

import asyncio
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import probatio

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.loader import async_get_integration

from .const import DOMAIN, PANEL_STATIC_URL, PANEL_URL_PATH
from .calibration_session import CalibrationManager
from .health import SystemHealth
from .onboarding import discover_areas, discover_bsblan, discover_entities

FRONTEND_DIR = Path(__file__).parent / "frontend"
STATIC_REGISTERED = f"{DOMAIN}_static_registered"
REGISTERED = f"{DOMAIN}_websocket_registered"
PLATFORMS = [Platform.SENSOR, Platform.NUMBER]


def _panel_digest():
    return sha256((FRONTEND_DIR / "panel.js").read_bytes()).hexdigest()[:16]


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
        return
    await hass.config_entries.async_reload(entry.entry_id)


def _remove_obsolete_calibration_entities(hass, entry):
    """Remove only calibration entities belonging to removed zone/area pairs."""
    model = _model(entry)
    expected = {
        f'{entry.entry_id}:calibration:{zone["id"]}:{area}:{category}:{kind}'
        for zone in (model or {}).get("zones", [])
        for area in zone.get("area_ids", [])
        for category in ("temperature", "humidity")
        for kind in ("last", "interval")
    }
    registry = er.async_get(hass)
    for entity in list(registry.entities.values()):
        identifier = getattr(entity, "unique_id", "") or ""
        if (entity.platform == DOMAIN and getattr(entity, "config_entry_id", None) == entry.entry_id
                and identifier.startswith(f"{entry.entry_id}:calibration:") and identifier not in expected):
            registry.async_remove(entity.entity_id)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/systems"})
@websocket_api.async_response
async def websocket_systems(hass, connection, msg):
    """Return saved structures and currently discoverable sources."""
    health = hass.data.get(DOMAIN, {}).get("health")
    if health:
        health.refresh()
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
        "health": health.warnings if health else {},
    })


@websocket_api.websocket_command({
    probatio.Required("type"): f"{DOMAIN}/calibration",
    probatio.Required("entry_id"): str,
    probatio.Required("action"): str,
    probatio.Optional("entity_id"): str,
    probatio.Optional("entity_ids"): [str],
    probatio.Optional("category"): str,
    probatio.Optional("method"): str,
    probatio.Optional("reference"): object,
    probatio.Optional("unit"): str,
    probatio.Optional("master"): str,
    probatio.Optional("pause_learning"): bool,
    probatio.Optional("tolerance"): object,
    probatio.Optional("confirmed"): bool,
})
@websocket_api.async_response
async def websocket_calibration(hass, connection, msg):
    """Read or update the explicitly controlled calibration session."""
    manager = hass.data[DOMAIN]["calibration"]
    entry_id, action = msg["entry_id"], msg["action"]
    try:
        if entry_id not in hass.data[DOMAIN]["entries"]:
            raise ValueError("Heating system is not loaded")
        if action != "view" and (connection.user is None or not connection.user.is_admin):
            raise Unauthorized
        incomplete = None
        if action == "prepare":
            raise ValueError("This calibration panel is outdated. Reload the browser to load the live calibration panel.")
        if action == "begin_live":
            await manager.begin_live(entry_id, msg.get("pause_learning", False))
        elif action in ("add_live", "remove_live"):
            await manager.live_participant(entry_id, msg.get("entity_id"), msg.get("category"), action == "add_live")
        elif action == "reference_live":
            await manager.live_reference(entry_id, msg.get("category"), msg.get("method"),
                                         msg.get("reference"), msg.get("unit"), msg.get("master"),
                                         msg.get("tolerance"))
        elif action == "confirm_live":
            await manager.live_confirm(entry_id, msg.get("entity_id"), msg.get("category"), msg.get("confirmed"))
        elif action == "finish_live":
            incomplete = await manager.finish_live(entry_id)
        elif action == "cancel":
            await manager.cancel(entry_id)
        elif action != "view":
            raise ValueError("Unsupported calibration action")
        await manager.refresh_live(entry_id)
        response = manager.view(entry_id)
        if incomplete is not None:
            response["incomplete"] = incomplete
        connection.send_result(msg["id"], response)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_calibration", str(err))


@websocket_api.websocket_command({
    probatio.Required("type"): f"{DOMAIN}/fix_health",
    probatio.Required("entry_id"): str,
    probatio.Required("issue_id"): str,
    probatio.Required("entity_id"): str,
})
@websocket_api.async_response
async def websocket_fix_health(hass, connection, msg):
    """Apply an explicitly selected, supported health fix."""
    if connection.user is None or not connection.user.is_admin:
        raise Unauthorized
    runtime = hass.data[DOMAIN]
    try:
        if msg["entry_id"] not in runtime["entries"]:
            raise ValueError("Heating system is not loaded")
        runtime["health"].apply_area_sensor(msg["entry_id"], msg["issue_id"], msg["entity_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_health_fix", str(err))
        return
    connection.send_result(msg["id"], runtime["health"].warnings)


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
            websocket_api.async_register_command(hass, websocket_calibration)
            websocket_api.async_register_command(hass, websocket_fix_health)
            hass.data[REGISTERED] = True
        if not runtime["entries"]:
            def get_model(entry_id):
                return next(
                    (_model(item) for item in hass.config_entries.async_entries(DOMAIN)
                     if item.entry_id == entry_id),
                    None,
                )
            runtime["calibration"] = CalibrationManager(hass, get_model)
            await runtime["calibration"].load()
            runtime["health"] = SystemHealth(hass, runtime["calibration"], runtime["entries"])
            runtime["health_unsubscribe"] = runtime["calibration"].add_listener(runtime["health"].refresh)

            @callback
            def refresh_health(_now):
                runtime["health"].refresh()

            runtime["health_timer"] = async_track_time_interval(
                hass, refresh_health, timedelta(minutes=5)
            )
            integration = await async_get_integration(hass, DOMAIN)
            digest = await hass.async_add_executor_job(_panel_digest)
            await panel_custom.async_register_panel(
                hass,
                frontend_url_path=PANEL_URL_PATH,
                webcomponent_name="better-heating-panel",
                sidebar_title="Better Heating",
                sidebar_icon="mdi:radiator",
                module_url=f"{PANEL_STATIC_URL}/panel.js?v={integration.version}-{digest}",
            )
        _sync_devices(hass, entry)
        _remove_obsolete_calibration_entities(hass, entry)
        await runtime["calibration"].sync_groups(entry.entry_id)
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        entry.async_on_unload(entry.add_update_listener(_async_options_updated))
        runtime["entries"].add(entry.entry_id)
        runtime["health"].refresh()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove the shared panel only after the last system unloads."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime = hass.data[DOMAIN]
    async with runtime["lock"]:
        runtime["entries"].discard(entry.entry_id)
        if not runtime["entries"]:
            runtime["calibration"].stop()
            runtime["health_timer"]()
            runtime["health_unsubscribe"]()
            frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove this system's persisted state after restoring any paused learning."""
    runtime = hass.data.setdefault(DOMAIN, {"entries": set(), "lock": asyncio.Lock()})
    async with runtime["lock"]:
        await Store(hass, 1, f"{DOMAIN}.onboarding.{entry.entry_id}").async_remove()
        manager = runtime.get("calibration")
        temporary_manager = manager is None
        if temporary_manager:
            store = Store(hass, 1, f"{DOMAIN}.calibration")
            if await store.async_load() is not None:
                manager = CalibrationManager(hass, lambda _entry_id: None)
                await manager.load()
        if manager is not None:
            await manager.remove_entry(entry.entry_id)
            if temporary_manager:
                manager.stop()
        health = runtime.get("health")
        if health:
            health.remove_entry(entry.entry_id)
        else:
            registry = ir.async_get(hass)
            for domain, issue_id in list(registry.issues):
                if domain == DOMAIN and issue_id.startswith(f"health:{entry.entry_id}:"):
                    ir.async_delete_issue(hass, DOMAIN, issue_id)
