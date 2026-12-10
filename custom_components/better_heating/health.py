"""System health checks and Home Assistant Repairs synchronization."""

import hashlib
from datetime import datetime, timedelta, timezone

from homeassistant.helpers import area_registry, issue_registry as ir

from .const import DOMAIN, PANEL_URL_PATH
from .onboarding import discover_areas, discover_entities


def _values(value):
    if not value:
        return []
    return value if isinstance(value, list) else [value]


def _issue_id(entry_id, key):
    digest = hashlib.sha256("\0".join(str(part) for part in key).encode()).hexdigest()[:20]
    return f"health:{entry_id}:{digest}"


def warnings_for_entry(hass, entry, model, manager):
    """Compare configured sources only where their identity can be verified."""
    areas = {area["id"]: area for area in discover_areas(hass)[0]}
    entities = discover_entities(hass)
    entity_metadata = {entity["entity_id"]: entity for entity in entities}
    integrations = {
        item.entry_id: item
        for domain in ("better_thermostat", "thermal_comfort")
        for item in hass.config_entries.async_entries(domain)
    }
    warnings = []

    def add(key, message, href=None, fix=None):
        warnings.append({
            "id": _issue_id(entry.entry_id, key), "entry_id": entry.entry_id,
            "message": message,
            "action": "area_sensor" if fix else "calibration" if key[-1] == "calibration" else "settings",
            "href": href, "fix": fix,
        })

    outdoor = model.get("outdoor", {})
    if not any(_values(value) for value in outdoor.values()):
        add(("outdoor", "missing"), f'{model["name"]}: no outdoor entities are selected.')
    weather = set(_values(outdoor.get("weather")))
    for purpose in ("temperature", "humidity", "pressure", "wind_speed"):
        weather.update(item for item in _values(outdoor.get(purpose)) if item.startswith("weather."))

    def outdoor_sources(purpose, with_weather=False):
        sensors = {item for item in _values(outdoor.get(purpose)) if not item.startswith("weather.")}
        return sensors | weather if with_weather else sensors

    now = datetime.now(timezone.utc)
    for category, label in (("generators", "generator"), ("circuits", "heating circuit"), ("zones", "heating zone")):
        if not model.get(category):
            add((category, "missing"), f'{model["name"]}: no {label} is configured.')
    generators = {item["id"]: item for item in model.get("generators", [])}
    for generator in generators.values():
        label = f'{model["name"]} / {generator["name"]}'
        if not generator.get("source"):
            add((generator["id"], "source"), f"{label}: no BSB-LAN controller is linked.")
        if generator.get("kind") in ("central", "both") and not any(
            circuit.get("generator_id") == generator["id"] for circuit in model.get("circuits", [])
        ):
            add((generator["id"], "circuit"), f"{label}: no heating circuit is linked.")
        if generator.get("kind") in ("decentral", "both") and not any(
            generator["id"] in zone.get("generator_ids", []) for zone in model.get("zones", [])
        ):
            add((generator["id"], "zone"), f"{label}: no heating zone is linked directly.")
    for circuit in model.get("circuits", []):
        label = f'{model["name"]} / {circuit["name"]}'
        if not circuit.get("generator_id"):
            add((circuit["id"], "generator"), f"{label}: no generator is linked.")
        else:
            generator = generators.get(circuit["generator_id"])
            if not generator or generator.get("kind") not in ("central", "both"):
                add((circuit["id"], "generator"), f"{label}: the linked generator is missing or not central.")
        if not circuit.get("source"):
            add((circuit["id"], "source"), f"{label}: no BSB-LAN circuit is linked.")
        if not any(circuit["id"] in zone.get("circuit_ids", []) for zone in model.get("zones", [])):
            add((circuit["id"], "zone"), f"{label}: no heating zone is linked.")
    for zone in model.get("zones", []):
        label = f'{model["name"]} / {zone["name"]}'
        if not zone.get("area_ids"):
            add((zone["id"], "area"), f"{label}: no Home Assistant area is linked.")
        if not zone.get("circuit_ids") and not zone.get("generator_ids"):
            add((zone["id"], "supply"), f"{label}: no heating circuit or generator is linked.")
        if not zone.get("device_ids") and not any(_values(value) for value in zone.get("entities", {}).values()) and not zone.get("source_entity_ids"):
            add((zone["id"], "source"), f"{label}: no devices or source entities are linked.")
        for generator_id in zone.get("generator_ids", []):
            generator = generators.get(generator_id)
            if not generator or generator.get("kind") not in ("decentral", "both"):
                add((zone["id"], generator_id, "generator"),
                    f"{label}: the linked generator is missing or not decentral.")
        selected_sources = set(zone.get("source_entity_ids", []))
        for value in zone.get("entities", {}).values():
            selected_sources.update(_values(value))
        for entity_id in sorted(selected_sources):
            state = hass.states.get(entity_id)
            metadata = entity_metadata.get(entity_id)
            if not state or getattr(state, "state", None) in ("unknown", "unavailable"):
                reason = "disabled" if metadata and metadata["disabled"] else "unavailable or missing"
                add((zone["id"], entity_id, "unavailable"), f"{label}: {entity_id} is {reason}.")
        for area_id in dict.fromkeys(zone.get("area_ids", [])):
            area = areas.get(area_id)
            label = f'{model["name"]} / {zone["name"]} / {area["name"] if area else area_id}'
            if not area:
                add((zone["id"], area_id, "missing_area"), f"{label}: area is no longer available.")
                continue
            for category in ("temperature", "humidity"):
                field = f"{category}_entity_id"
                if not area[field]:
                    candidates = [
                        {"entity_id": item["entity_id"], "name": item["name"]}
                        for item in entities
                        if item["area_id"] == area_id and item["domain"] == "sensor"
                        and item["device_class"] == category and not item["disabled"]
                        and (state := hass.states.get(item["entity_id"])) is not None
                        and state.state not in ("unknown", "unavailable")
                        and state.attributes.get("device_class") == category
                    ]
                    candidates.sort(key=lambda item: (item["name"].casefold(), item["entity_id"]))
                    fix = {"area_id": area_id, "category": category, "candidates": candidates} if candidates else None
                    add((zone["id"], area_id, category, "missing_source"),
                        f"{label}: no {category} sensor is configured in the Home Assistant area.", fix=fix)
                group = manager.group(entry.entry_id, zone["id"], area_id, category)
                last = group.get("last")
                if not last:
                    add((zone["id"], area_id, category, "calibration"),
                        f"{label}: {category} has not been calibrated.")
                elif datetime.fromisoformat(last) + timedelta(days=group.get("interval", 365)) <= now:
                    add((zone["id"], area_id, category, "calibration"),
                        f"{label}: {category} calibration is due.")

            sources = {
                (entity["platform"], entity.get("config_entry_id"), entity["entity_id"])
                for entity in entities
                if entity["area_id"] == area_id and not entity["disabled"]
                and ((entity["platform"] == "better_thermostat" and entity["domain"] == "climate")
                     or (entity["platform"] == "thermal_comfort" and entity["domain"] == "sensor"))
            }
            seen = set()
            for platform, source_entry_id, entity_id in sorted(sources, key=lambda item: (item[0], item[1] or "", item[2])):
                identity = (platform, source_entry_id or entity_id)
                if identity in seen:
                    continue
                seen.add(identity)
                source_entry = integrations.get(source_entry_id)
                if not source_entry:
                    add((zone["id"], area_id, *identity, "unverified"),
                        f"{label}: {platform} settings for {entity_id} cannot be verified.")
                    continue
                settings = {**source_entry.data, **source_entry.options}
                if ("temperature_sensor" not in settings
                        or (platform == "thermal_comfort" and "humidity_sensor" not in settings)):
                    add((zone["id"], area_id, *identity, "unverified"),
                        f"{label}: {platform} sensor settings for {source_entry.title} cannot be verified.")
                    continue
                comparisons = [
                    ("temperature_sensor", {area["temperature_entity_id"]} if area["temperature_entity_id"] else set(), "area temperature"),
                    ("humidity_sensor", {area["humidity_entity_id"]} if area["humidity_entity_id"] else set(), "area humidity"),
                ]
                if platform == "better_thermostat":
                    comparisons += [
                        ("outdoor_sensor", outdoor_sources("temperature"), "outdoor temperature"),
                        ("weather", weather, "weather"),
                    ]
                else:
                    comparisons += [
                        ("outdoor_temperature_sensor", outdoor_sources("temperature", True), "outdoor temperature"),
                        ("outdoor_humidity_sensor", outdoor_sources("humidity", True), "outdoor humidity"),
                        ("pressure_sensor", outdoor_sources("pressure", True), "outdoor pressure"),
                        ("wind_speed_sensor", outdoor_sources("wind_speed", True), "wind speed"),
                    ]
                for field, expected, purpose in comparisons:
                    if expected and settings.get(field) not in expected:
                        actual = settings.get(field) or "not configured"
                        add((zone["id"], area_id, *identity, field),
                            f"{label}: {source_entry.title} uses {actual} for {purpose}; expected one of {', '.join(sorted(expected))}.",
                            f"/config/integrations/integration/{platform}?config_entry={source_entry.entry_id}")
    return warnings


class SystemHealth:
    """Keep warnings and Repairs issues consistent."""

    def __init__(self, hass, manager, active_entries):
        self.hass = hass
        self.manager = manager
        self.active_entries = active_entries
        self.warnings = {}

    def refresh(self):
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id not in self.active_entries:
                continue
            model = self.manager.get_model(entry.entry_id)
            warnings = warnings_for_entry(self.hass, entry, model, self.manager) if model else []
            self.warnings[entry.entry_id] = warnings
            expected = {item["id"] for item in warnings}
            registry = ir.async_get(self.hass)
            for domain, issue_id in list(registry.issues):
                if domain == DOMAIN and issue_id.startswith(f"health:{entry.entry_id}:") and issue_id not in expected:
                    ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            for warning in warnings:
                ir.async_create_issue(
                    self.hass, DOMAIN, warning["id"], is_fixable=bool(warning["fix"]),
                    config_entry_id=entry.entry_id, severity=ir.IssueSeverity.WARNING,
                    translation_key="system_health", translation_placeholders={"message": warning["message"]},
                    data={"entry_id": entry.entry_id, "warning_id": warning["id"]} if warning["fix"] else None,
                    learn_more_url=f"homeassistant://{PANEL_URL_PATH}#system-health",
                )

    def remove_entry(self, entry_id):
        self.warnings.pop(entry_id, None)
        registry = ir.async_get(self.hass)
        for domain, issue_id in list(registry.issues):
            if domain == DOMAIN and issue_id.startswith(f"health:{entry_id}:"):
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def apply_area_sensor(self, entry_id, warning_id, entity_id):
        """Set a missing area sensor only after validating the current warning."""
        self.refresh()
        warning = next(
            (item for item in self.warnings.get(entry_id, []) if item["id"] == warning_id),
            None,
        )
        fix = warning.get("fix") if warning else None
        if not fix or entity_id not in {item["entity_id"] for item in fix["candidates"]}:
            raise ValueError("This issue or sensor is no longer available")
        registry = area_registry.async_get(self.hass)
        area = registry.async_get_area(fix["area_id"])
        field = f'{fix["category"]}_entity_id'
        if not area or getattr(area, field, None):
            raise ValueError("The area already has a sensor or no longer exists")
        registry.async_update(fix["area_id"], **{field: entity_id})
        self.refresh()
