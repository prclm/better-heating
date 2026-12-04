"""Guided configuration of a physical heating system."""

from copy import deepcopy
from uuid import uuid4

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .onboarding import discover_areas, discover_bsblan


def _select(options, multiple=False):
    return SelectSelector(SelectSelectorConfig(options=options, multiple=multiple))


def _option(value, label):
    return {"value": value, "label": label}


def _choices(items):
    return [_option(item["id"], item["name"]) for item in items]


def _with_missing(options, selected):
    known = {option["value"] for option in options}
    return options + [_option(value, f"{value} (no longer available)") for value in selected if value not in known]


def validate_model(model):
    """Validate the complete topology without relying on UI input."""
    if not model["name"].strip():
        return "name_required"
    generators, circuits, zones = model["generators"], model["circuits"], model["zones"]
    if not generators or not circuits or not zones:
        return "incomplete"
    all_items = generators + circuits + zones
    ids = [item["id"] for item in all_items]
    if len(set(ids)) != len(ids) or any(not item["name"].strip() for item in all_items):
        return "invalid_model"
    central = {item["id"] for item in generators if item["kind"] in ("central", "both")}
    decentral = {item["id"] for item in generators if item["kind"] in ("decentral", "both")}
    if any(item["kind"] not in ("central", "decentral", "both") for item in generators):
        return "invalid_model"
    circuit_ids = {item["id"] for item in circuits}
    if any(item["generator_id"] not in central for item in circuits):
        return "invalid_relationship"
    for zone in zones:
        if not zone["circuit_ids"] and not zone["generator_ids"]:
            return "invalid_relationship"
        if not set(zone["circuit_ids"]) <= circuit_ids or not set(zone["generator_ids"]) <= decentral:
            return "invalid_relationship"
    if any(not any(circuit["id"] in zone["circuit_ids"] for zone in zones) for circuit in circuits):
        return "unassigned_circuit"
    if any(not any(circuit["generator_id"] == generator for circuit in circuits) for generator in central):
        return "unassigned_generator"
    if any(not any(generator in zone["generator_ids"] for zone in zones) for generator in decentral):
        return "unassigned_generator"
    return None


class SystemFlow:
    """Common steps for creating and editing a system."""

    def _initialize(self, model=None):
        self.model = deepcopy(model) if model else {
            "name": "", "generators": [], "circuits": [], "zones": []
        }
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
            data_schema=vol.Schema({vol.Required("name", default=self.model["name"]): str}),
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
        return self.async_show_form(
            step_id="menu",
            data_schema=vol.Schema({vol.Required("action"): _select([
                _option("generators", "Add or edit generators"),
                _option("circuits", "Add or edit heating circuits"),
                _option("zones", "Add or edit heating zones"),
                _option("name", "Change system name"),
                _option("finish", "Review and save"),
            ])}),
            description_placeholders={
                "system": self.model["name"],
                "generators": ", ".join(item["name"] for item in self.model["generators"]) or "—",
                "circuits": ", ".join(item["name"] for item in self.model["circuits"]) or "—",
                "zones": ", ".join(item["name"] for item in self.model["zones"]) or "—",
            },
            errors=errors or {},
        )

    async def async_step_choose(self, user_input=None):
        if user_input is not None:
            selected = user_input["item"]
            self.current = next((item for item in self.model[self.category] if item["id"] == selected), None)
            return await getattr(self, f"async_step_{self.category[:-1]}")()
        return self.async_show_form(
            step_id="choose",
            data_schema=vol.Schema({vol.Required("item"): _select(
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
            vol.Required("name", default=current.get("name", "")): str,
            vol.Required("kind", default=current.get("kind", "central")): _select([
                _option("central", "Central"), _option("decentral", "Decentral"),
                _option("both", "Central and decentral"),
            ]),
            vol.Optional("source", default=current.get("source", "")): _select(
                [_option("", "None / manually entered")] + options
            ),
        }
        if self.current:
            schema[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="generator", data_schema=vol.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_circuit(self, user_input=None):
        current = self.current or {}
        generators = [item for item in self.model["generators"] if item["kind"] in ("central", "both")]
        if not generators:
            return await self.async_step_menu(errors={"base": "central_required"})
        _, circuits = discover_bsblan(self.hass)
        options = _with_missing(_choices(circuits), [current["source"]] if current.get("source") else [])
        if user_input is not None:
            if user_input.get("delete") and self.current:
                self.model["circuits"].remove(self.current)
                return await self.async_step_menu()
            if user_input["name"].strip():
                self._save_item({
                    "name": user_input["name"].strip(), "generator_id": user_input["generator_id"],
                    "source": user_input.get("source", ""),
                })
                return await self.async_step_menu()
        generator_options = _with_missing(_choices(generators), [current["generator_id"]] if current.get("generator_id") else [])
        schema = {
            vol.Required("name", default=current.get("name", "")): str,
            vol.Required("generator_id", default=current.get("generator_id", generators[0]["id"])): _select(generator_options),
            vol.Optional("source", default=current.get("source", "")): _select(
                [_option("", "None / manually entered")] + options
            ),
        }
        if self.current:
            schema[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="circuit", data_schema=vol.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_zone(self, user_input=None):
        current = self.current or {}
        areas, unassigned = discover_areas(self.hass)
        source_options = []
        for area in areas:
            for source in area["sources"]:
                source_options.append(_option(
                    source["entity_id"],
                    f'{area["name"]}: {source["name"]} ({source["entity_id"]}, {source["integration"]}{"; disabled" if source["disabled"] else ""})',
                ))
        for source in unassigned:
            source_options.append(_option(
                source["entity_id"],
                f'Unassigned: {source["name"]} ({source["entity_id"]}, {source["integration"]}{"; disabled" if source["disabled"] else ""})',
            ))
        decentral = [item for item in self.model["generators"] if item["kind"] in ("decentral", "both")]
        if user_input is not None:
            if user_input.get("delete") and self.current:
                self.model["zones"].remove(self.current)
                return await self.async_step_menu()
            if user_input["name"].strip():
                self._save_item({
                    "name": user_input["name"].strip(),
                    "area_ids": user_input.get("area_ids", []),
                    "source_entity_ids": user_input.get("source_entity_ids", []),
                    "circuit_ids": user_input.get("circuit_ids", []),
                    "generator_ids": user_input.get("generator_ids", []),
                })
                return await self.async_step_menu()
        area_options = [
            _option(area["id"], f'{area["name"]}{" (suggested)" if area["sources"] else ""}')
            for area in areas
        ]
        selected_areas = current.get("area_ids", self.legacy_area_ids if not self.model["zones"] else [])
        schema = {
            vol.Required("name", default=current.get("name", "")): str,
            vol.Optional("area_ids", default=selected_areas): _select(
                _with_missing(area_options, selected_areas), True),
            vol.Optional("source_entity_ids", default=current.get("source_entity_ids", [])): _select(
                _with_missing(source_options, current.get("source_entity_ids", [])), True),
            vol.Optional("circuit_ids", default=current.get("circuit_ids", [])): _select(
                _with_missing(_choices(self.model["circuits"]), current.get("circuit_ids", [])), True),
            vol.Optional("generator_ids", default=current.get("generator_ids", [])): _select(
                _with_missing(_choices(decentral), current.get("generator_ids", [])), True),
        }
        if self.current:
            schema[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(step_id="zone", data_schema=vol.Schema(schema),
                                    errors={"base": "name_required"} if user_input is not None else {})

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            if user_input["confirm"]:
                return self._commit()
            return await self.async_step_menu()
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            description_placeholders={"summary": self._summary()},
        )

    def _summary(self):
        names = {item["id"]: item["name"] for item in self.model["generators"] + self.model["circuits"]}
        lines = [self.model["name"]]
        lines += [f'{item["name"]} ({item["kind"]}, source: {item["source"] or "manual"})' for item in self.model["generators"]]
        lines += [f'{item["name"]} <- {names[item["generator_id"]]} (source: {item["source"] or "manual"})' for item in self.model["circuits"]]
        lines += [
            f'{item["name"]} <- {", ".join(names[id] for id in item["circuit_ids"] + item["generator_ids"])}; areas: {", ".join(item["area_ids"]) or "none"}; sources: {", ".join(item["source_entity_ids"]) or "none"}'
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
