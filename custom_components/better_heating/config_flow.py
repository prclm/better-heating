"""Guided configuration of a physical heating system."""

from copy import deepcopy
from uuid import uuid4

import probatio

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.helpers.selector import (
    EntitySelector,
    SelectSelector,
    SelectSelectorConfig,
)
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .bsb_lan_presets import PARAMETER_GROUPS
from .onboarding import discover_areas, discover_bsblan, discover_entities, discover_zone_devices


def _select(options, multiple=False):
    return SelectSelector(SelectSelectorConfig(options=options, multiple=multiple))


def _option(value, label):
    return {"value": value, "label": label}


def _choices(items):
    return [_option(item["id"], item["name"]) for item in items]


def _with_missing(options, selected):
    known = {option["value"] for option in options}
    return options + [_option(value, f"{value} (no longer available)") for value in selected if value not in known]


def _entity_values(value):
    """Normalize entity selector values from old single-select configurations."""
    if not value:
        return []
    return value if isinstance(value, list) else [value]


def _display_entity_values(value):
    """Format one or more entity IDs for the confirmation summary."""
    return ", ".join(_entity_values(value))


def _is_outdoor_bsblan_sensor(entity):
    """Recognize BSB-LAN temperature sensors that identify themselves as outdoors."""
    identity = " ".join(
        (entity["name"], entity["entity_id"], entity["unique_id"])
    ).casefold()
    return entity["platform"] == "bsblan" and any(
        marker in identity for marker in ("outdoor", "outside", "außen", "aussen", "ambient")
    )


def validate_model(model):
    """Validate the complete topology without relying on UI input."""
    if not model["name"].strip():
        return "name_required"
    generators, circuits, zones = model["generators"], model["circuits"], model["zones"]
    all_items = generators + circuits + zones
    ids = [item["id"] for item in all_items]
    if len(set(ids)) != len(ids) or any(not item["name"].strip() for item in all_items):
        return "invalid_model"
    if any(item["kind"] not in ("central", "decentral", "both") for item in generators):
        return "invalid_model"
    return None


class SystemFlow:
    """Common steps for creating and editing a system."""

    def _initialize(self, model=None):
        self.model = deepcopy(model) if model else {
            "name": "", "generators": [], "circuits": [], "zones": [],
            "outdoor": {},
            "bsb_lan": {"controller_id": "", "groups": []},
        }
        self.model.setdefault("outdoor", {})
        self.model.setdefault("bsb_lan", {"controller_id": "", "groups": []})
        self.model["bsb_lan"].setdefault("controller_id", "")
        self.model["bsb_lan"].setdefault("groups", [])
        self.current = None
        self.legacy_area_ids = []

    async def async_step_system(self, user_input=None):
        if user_input is not None:
            name = user_input["name"].strip()
            if name:
                self.model["name"] = name
                return await self.async_step_menu()
            errors = {"base": "name_required"}
        else:
            errors = {}
        return self.async_show_form(
            step_id="system",
            data_schema=probatio.Schema({probatio.Required("name", default=self.model["name"]): str}),
            errors=errors,
        )

    async def async_step_menu(self, user_input=None, errors=None):
        if user_input is not None:
            action = user_input["action"]
            if action == "name":
                return await self.async_step_system()
            if action == "finish":
                error = validate_model(self.model)
                if error:
                    errors = {"base": error}
                else:
                    return await self.async_step_confirm()
            elif action in ("generators", "circuits", "zones"):
                self.category = action
                return await self.async_step_choose()
            elif action == "outdoor":
                return await self.async_step_outdoor()
            elif action == "bsb_lan":
                return await self.async_step_bsb_lan()
        return self.async_show_form(
            step_id="menu",
            data_schema=probatio.Schema({probatio.Required("action"): _select([
                _option("generators", "Add or edit generators"),
                _option("circuits", "Add or edit heating circuits"),
                _option("zones", "Add or edit heating zones"),
                _option("outdoor", "Configure outdoor conditions"),
                _option("bsb_lan", "Configure BSB-LAN data groups"),
                _option("name", "Change system name"),
                _option("finish", "Review and save"),
            ])}),
            description_placeholders={
                "system": self.model["name"],
                "generators": ", ".join(item["name"] for item in self.model["generators"]) or "—",
                "circuits": ", ".join(item["name"] for item in self.model["circuits"]) or "—",
                "zones": ", ".join(item["name"] for item in self.model["zones"]) or "—",
                "bsb_lan": self._bsb_lan_summary(),
                "outdoor": ", ".join(
                    f'{purpose}: {", ".join(_entity_values(value))}'
                    for purpose, value in self.model.get("outdoor", {}).items() if value
                ) or "not configured",
            },
            errors=errors or {},
        )

    def _bsb_lan_summary(self):
        config = self.model.get("bsb_lan", {})
        selected = {group.id: group.label for group in PARAMETER_GROUPS}
        groups = [selected[group_id] for group_id in config.get("groups", []) if group_id in selected]
        return ", ".join(groups) or "not configured"

    async def async_step_bsb_lan(self, user_input=None):
        controllers, _ = discover_bsblan(self.hass)
        config = self.model["bsb_lan"]
        controller_options = _with_missing(
            _choices(controllers),
            [config["controller_id"]] if config["controller_id"] else [],
        )
        group_options = [_option(group.id, group.label) for group in PARAMETER_GROUPS]
        if user_input is not None:
            config["controller_id"] = user_input.get("controller_id", "")
            config["groups"] = user_input.get("groups", [])
            return await self.async_step_menu()
        return self.async_show_form(
            step_id="bsb_lan",
            data_schema=probatio.Schema({
                probatio.Optional("controller_id", default=config["controller_id"]): _select(
                    [_option("", "None / select later")] + controller_options
                ),
                probatio.Optional("groups", default=config["groups"]): _select(group_options, True),
            }),
        )

    async def async_step_choose(self, user_input=None):
        if user_input is not None:
            selected = user_input["item"]
            self.current = next((item for item in self.model[self.category] if item["id"] == selected), None)
            return await getattr(self, f"async_step_{self.category[:-1]}")()
        return self.async_show_form(
            step_id="choose",
            data_schema=probatio.Schema({probatio.Required("item"): _select(
                [_option("__new__", "Add new")] + _choices(self.model[self.category])
            )}),
            description_placeholders={"category": self.category},
        )

    def _save_item(self, item):
        if self.current is None:
            item["id"] = uuid4().hex
            self.model[self.category].append(item)
        else:
            item["id"] = self.current["id"]
            self.current.clear()
            self.current.update(item)

    async def async_step_generator(self, user_input=None):
        current = self.current or {}
        controllers, _ = discover_bsblan(self.hass)
        options = _with_missing(_choices(controllers), [current["source"]] if current.get("source") else [])
        if user_input is not None:
            if user_input.get("delete") and self.current:
                self.model["generators"].remove(self.current)
                return await self.async_step_menu()
            if user_input["name"].strip():
                self._save_item({
                    "name": user_input["name"].strip(), "kind": user_input["kind"],
                    "source": user_input.get("source", ""),
                })
                return await self.async_step_menu()
        schema = {
            probatio.Required("name", default=current.get("name", "")): str,
            probatio.Required("kind", default=current.get("kind", "central")): _select([
                _option("central", "Central"), _option("decentral", "Decentral"),
                _option("both", "Central and decentral"),
            ]),
            probatio.Optional("source", default=current.get("source", "")): _select(
                [_option("", "None / manually entered")] + options
            ),
        }
        if self.current:
            schema[probatio.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="generator", data_schema=probatio.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_outdoor(self, user_input=None):
        """Select standalone outdoor sensors and weather fallbacks."""
        purposes = ("temperature", "humidity", "pressure", "wind_speed", "weather")

        def normalize(config):
            result = {purpose: [] for purpose in purposes}
            for purpose in purposes:
                for entity_id in _entity_values(config.get(purpose)):
                    destination = "weather" if entity_id.startswith("weather.") else purpose
                    if entity_id not in result[destination]:
                        result[destination].append(entity_id)
            return result

        if user_input is not None:
            self.model["outdoor"] = normalize(user_input)
            return await self.async_step_menu()

        discovered = discover_entities(self.hass)
        selected_config = normalize(self.model["outdoor"])
        schema = {}
        for purpose in purposes:
            candidates = [
                entity for entity in discovered
                if (entity["domain"] == "weather" if purpose == "weather" else
                    entity["domain"] == "sensor" and
                    (entity["device_class"] == purpose or
                     purpose == "pressure" and entity["device_class"] == "atmospheric_pressure"))
            ]
            candidates.sort(key=lambda entity: (
                not _is_outdoor_bsblan_sensor(entity),
                entity["name"].casefold(),
            ))
            suggestions = [
                entity["entity_id"] for entity in candidates
                if purpose == "temperature" and _is_outdoor_bsblan_sensor(entity)
            ]
            selected = selected_config[purpose]
            if purpose == "temperature" and purpose not in self.model["outdoor"]:
                selected = suggestions
            include_entities = sorted({
                entity["entity_id"] for entity in candidates
            } | set(selected))
            schema[probatio.Optional(purpose, default=selected)] = EntitySelector({
                "multiple": True,
                "reorder": True,
                "include_entities": include_entities,
                "filter": [{"domain": "weather"}] if purpose == "weather" else [
                    {"domain": "sensor", "device_class": device_class}
                    for device_class in (("pressure", "atmospheric_pressure") if purpose == "pressure" else (purpose,))
                ],
            })
        return self.async_show_form(step_id="outdoor", data_schema=probatio.Schema(schema))

    async def async_step_circuit(self, user_input=None):
        current = self.current or {}
        generators = [item for item in self.model["generators"] if item["kind"] in ("central", "both")]
        _, circuits = discover_bsblan(self.hass)
        options = _with_missing(_choices(circuits), [current["source"]] if current.get("source") else [])
        if user_input is not None:
            if user_input.get("delete") and self.current:
                self.model["circuits"].remove(self.current)
                return await self.async_step_menu()
            if user_input["name"].strip():
                self._save_item({
                    "name": user_input["name"].strip(), "generator_id": user_input.get("generator_id", ""),
                    "source": user_input.get("source", ""),
                })
                return await self.async_step_menu()
        generator_options = _with_missing(_choices(generators), [current["generator_id"]] if current.get("generator_id") else [])
        schema = {
            probatio.Required("name", default=current.get("name", "")): str,
            probatio.Optional("generator_id", default=current.get("generator_id", "")): _select(
                [_option("", "Not linked")] + generator_options),
            probatio.Optional("source", default=current.get("source", "")): _select(
                [_option("", "None / manually entered")] + options
            ),
        }
        if self.current:
            schema[probatio.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="circuit", data_schema=probatio.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_zone(self, user_input=None):
        current = self.current or {}
        areas, _ = discover_areas(self.hass)
        decentral = [item for item in self.model["generators"] if item["kind"] in ("decentral", "both")]
        if user_input is not None:
            if user_input.get("delete") and self.current:
                self.model["zones"].remove(self.current)
                return await self.async_step_menu()
            if user_input["name"].strip():
                self.zone_draft = {
                    "name": user_input["name"].strip(),
                    "area_ids": user_input.get("area_ids", []),
                    "source_entity_ids": current.get("source_entity_ids", []),
                    "circuit_ids": user_input.get("circuit_ids", []),
                    "generator_ids": user_input.get("generator_ids", []),
                    "device_ids": current.get("device_ids", []),
                    "entities": current.get("entities", {}),
                }
                return await self.async_step_zone_devices()
        area_options = [
            _option(area["id"], f'{area["name"]}{" — " + ", ".join(sorted({"Better Thermostat" if source["integration"] == "better_thermostat" else "Thermal Comfort" for source in area["sources"]})) + " found" if area["sources"] else ""}')
            for area in areas
        ]
        selected_areas = current.get("area_ids", self.legacy_area_ids if not self.model["zones"] else [])
        schema = {
            probatio.Required("name", default=current.get("name", "")): str,
            probatio.Optional("area_ids", default=selected_areas): _select(
                _with_missing(area_options, selected_areas), True),
            probatio.Optional("circuit_ids", default=current.get("circuit_ids", [])): _select(
                _with_missing(_choices(self.model["circuits"]), current.get("circuit_ids", [])), True),
            probatio.Optional("generator_ids", default=current.get("generator_ids", [])): _select(
                _with_missing(_choices(decentral), current.get("generator_ids", [])), True),
        }
        if self.current:
            schema[probatio.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="zone", data_schema=probatio.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_zone_devices(self, user_input=None):
        """Link discovered virtual devices from the selected areas."""
        if user_input is not None:
            self.zone_draft["device_ids"] = user_input.get("device_ids", [])
            return await self.async_step_zone_entities()
        options = _choices(discover_zone_devices(self.hass, self.zone_draft["area_ids"]))
        selected = self.zone_draft["device_ids"]
        if not selected and self.current and "device_ids" not in self.current:
            legacy = set(self.zone_draft["source_entity_ids"])
            available = {option["value"] for option in options}
            selected = sorted({
                source["device_id"]
                for area in discover_areas(self.hass)[0]
                for source in area["sources"]
                if source["entity_id"] in legacy and source["device_id"] in available
            })
        return self.async_show_form(
            step_id="zone_devices",
            data_schema=probatio.Schema({
                probatio.Optional("device_ids", default=selected): _select(
                    _with_missing(options, selected), True),
            }),
        )

    async def async_step_zone_entities(self, user_input=None):
        """Choose a separate entity for each data purpose."""
        purposes = ("thermostat", "room_temperature", "humidity", "dew_point")
        if user_input is not None:
            self.zone_draft["entities"] = {
                purpose: _entity_values(user_input.get(purpose))
                for purpose in purposes
            }
            if "legacy_sources" in user_input:
                self.zone_draft["source_entity_ids"] = user_input["legacy_sources"]
            self._save_item(self.zone_draft)
            return await self.async_step_menu()
        area_ids = set(self.zone_draft["area_ids"])
        areas = [
            area for area in discover_areas(self.hass)[0]
            if area["id"] in area_ids
        ]
        available = [
            entity for entity in discover_entities(self.hass)
            if entity["area_id"] in area_ids
        ]
        selected_devices = set(self.zone_draft["device_ids"])
        purpose_config = {
            "thermostat": [{"domain": "climate"}],
            "room_temperature": [
                {"domain": "sensor", "device_class": "temperature"},
                {"domain": "climate"},
            ],
            "humidity": [
                {"domain": "sensor", "device_class": "humidity"},
                {"domain": "climate"},
            ],
            "dew_point": [{"domain": "sensor", "device_class": "temperature"}],
        }
        schema = {}
        for purpose in purposes:
            def matches(entity):
                if purpose == "thermostat":
                    return entity["domain"] == "climate"
                if purpose == "room_temperature":
                    return (
                        entity["domain"] == "sensor"
                        and entity["device_class"] == "temperature"
                        and not (
                            entity["platform"] == "thermal_comfort"
                            and entity["unique_id"].lower().endswith("dew_point")
                        )
                    ) or (
                        entity["domain"] == "climate"
                        and entity["has_current_temperature"]
                    )
                if purpose == "humidity":
                    return (
                        entity["domain"] == "sensor"
                        and entity["device_class"] == "humidity"
                    ) or (
                        entity["domain"] == "climate"
                        and entity["has_current_humidity"]
                    )
                return (
                    entity["domain"] == "sensor"
                    and entity["device_class"] == "temperature"
                    and entity["platform"] == "thermal_comfort"
                    and entity["unique_id"].lower().endswith("dew_point")
                )

            candidates = [entity for entity in available if matches(entity)]
            candidates.sort(key=lambda entity: (
                entity["device_id"] not in selected_devices,
                entity["name"].casefold(),
            ))
            if purpose in ("room_temperature", "humidity"):
                field = "temperature_entity_id" if purpose == "room_temperature" else "humidity_entity_id"
                suggestions = list(dict.fromkeys(area[field] for area in areas if area[field]))
            else:
                suggestions = [entity["entity_id"] for entity in candidates]
            selected = _entity_values(self.zone_draft["entities"].get(purpose))
            if purpose not in self.zone_draft["entities"]:
                selected = suggestions
            include_entities = sorted({
                entity["entity_id"] for entity in candidates
            } | set(selected))
            selector_config = {
                "multiple": True,
                "reorder": True,
                "include_entities": include_entities,
                "filter": purpose_config[purpose],
            }
            schema[probatio.Optional(purpose, default=selected)] = EntitySelector(selector_config)
        legacy = self.zone_draft["source_entity_ids"]
        if legacy:
            options = [
                _option(entity["entity_id"], f'{entity["name"]} ({entity["entity_id"]})')
                for entity in available if entity["entity_id"] in legacy
            ]
            schema[probatio.Optional("legacy_sources", default=legacy)] = _select(
                _with_missing(options, legacy), True)
        missing = [
            f'{area["name"]}: {", ".join(label for field, label in (("temperature_entity_id", "temperature"), ("humidity_entity_id", "humidity")) if not area[field])}'
            for area in areas
            if not area["temperature_entity_id"] or not area["humidity_entity_id"]
        ]
        missing.extend(
            f"{area_id}: area no longer available"
            for area_id in sorted(area_ids - {area["id"] for area in areas})
        )
        return self.async_show_form(
            step_id="zone_entities", data_schema=probatio.Schema(schema),
            description_placeholders={"missing_area_sensors": "; ".join(missing) or "None"},
        )

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            if user_input["confirm"]:
                return self._commit()
            return await self.async_step_menu()
        return self.async_show_form(
            step_id="confirm",
            data_schema=probatio.Schema({probatio.Required("confirm", default=False): bool}),
            description_placeholders={"summary": self._summary()},
        )

    def _summary(self):
        names = {item["id"]: item["name"] for item in self.model["generators"] + self.model["circuits"]}
        lines = [self.model["name"]]
        lines.append(f'BSB-LAN groups: {self._bsb_lan_summary()}')
        outdoor = self.model.get("outdoor", {})
        lines.append(
            "Outdoor conditions: "
            + (", ".join(
                f"{purpose}: {_display_entity_values(value)}"
                for purpose, value in outdoor.items() if value
            ) or "not configured")
        )
        lines += [f'{item["name"]} ({item["kind"]}, source: {item["source"] or "manual"})' for item in self.model["generators"]]
        lines += [f'{item["name"]} <- {names.get(item["generator_id"], item["generator_id"] or "not linked")} (source: {item["source"] or "manual"})' for item in self.model["circuits"]]
        lines += [
            f'{item["name"]} <- {", ".join(names.get(id, id + " (missing)") for id in item["circuit_ids"] + item["generator_ids"]) or "not linked"}; areas: {", ".join(item["area_ids"]) or "none"}; devices: {", ".join(item.get("device_ids", [])) or "none"}; entities: {", ".join(f"{purpose}: {_display_entity_values(value)}" for purpose, value in item.get("entities", {}).items()) or "none"}; previous sources: {", ".join(item.get("source_entity_ids", [])) or "none"}'
            for item in self.model["zones"]
        ]
        return "\n\n".join(lines)

class BetterHeatingConfigFlow(SystemFlow, ConfigFlow, domain=DOMAIN):
    """Create one config entry per physical system."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        if not hasattr(self, "model"):
            self._initialize()
        return await self.async_step_system(user_input)

    def _commit(self):
        return self.async_create_entry(title=self.model["name"], data={"model": self.model})

    @staticmethod
    def async_get_options_flow(config_entry):
        return BetterHeatingOptionsFlow()


class BetterHeatingOptionsFlow(SystemFlow, OptionsFlow):
    """Edit a system without changing device identifiers."""

    async def async_step_init(self, user_input=None):
        if not hasattr(self, "model"):
            self._initialize(self.config_entry.options.get("model") or self.config_entry.data.get("model"))
            if not self.model["name"]:
                self.model["name"] = self.config_entry.title
            if not self.config_entry.options.get("model") and not self.config_entry.data.get("model"):
                saved = await Store(self.hass, 1, f"{DOMAIN}.onboarding.{self.config_entry.entry_id}").async_load()
                if saved is not None:
                    self.legacy_area_ids = saved["area_ids"]
        return await self.async_step_menu(user_input)

    def _commit(self):
        return self.async_create_entry(title="", data={"model": self.model})
