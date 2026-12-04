"""Focused tests using stand-ins for Home Assistant's registry and flow APIs."""

import importlib
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

COMPONENT = Path(__file__).parents[1] / "custom_components" / "better_heating"
PACKAGE = "_better_heating_test"


class FakeFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def async_show_form(self, *, step_id, **kwargs):
        return {"type": "form", "step_id": step_id, **kwargs}

    def async_create_entry(self, *, title, data):
        return {"type": "create_entry", "title": title, "data": data}


class FakeRegistry:
    def __init__(self):
        self.devices = {}
        self.created = []
        self.removed = []

    def async_get_or_create(self, *, config_entry_id, identifiers, **kwargs):
        identifier = next(iter(identifiers))
        existing = next((device for device in self.devices.values() if identifier in device.identifiers), None)
        if existing:
            existing.name = kwargs["name"]
            return existing
        device = SimpleNamespace(
            id=f"device-{len(self.devices)}", identifiers=identifiers,
            config_entry_id=config_entry_id, name=kwargs["name"], **{
                key: value for key, value in kwargs.items() if key != "name"
            },
        )
        self.devices[device.id] = device
        self.created.append(device)
        return device

    def async_get(self, device_id):
        return self.devices.get(device_id)

    def async_remove_device(self, device_id):
        self.removed.append(device_id)
        del self.devices[device_id]


class ScaffoldTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.registry = FakeRegistry()
        self.areas = []
        self.entities = {}
        self.storage = {}
        self.entries = []
        self.register_panel = AsyncMock()
        self.remove_panel = Mock()
        self.register_command = Mock()
        storage = self.storage

        class FakeStore:
            def __init__(self, hass, version, key):
                self.key = key

            async def async_load(self):
                return storage.get(self.key)

            async def async_remove(self):
                storage.pop(self.key, None)

        components = types.ModuleType("homeassistant.components")
        components.frontend = SimpleNamespace(async_remove_panel=self.remove_panel)
        components.panel_custom = SimpleNamespace(async_register_panel=self.register_panel)
        components.websocket_api = SimpleNamespace(
            websocket_command=lambda schema: lambda func: func,
            async_response=lambda func: func,
            async_register_command=self.register_command,
        )
        registry_module = SimpleNamespace(
            async_get=lambda hass: self.registry,
            async_entries_for_config_entry=lambda registry, entry_id: [
                device for device in registry.devices.values()
                if device.config_entry_id == entry_id and not getattr(device, "is_child", False)
            ],
            async_child_entries_for_config_entry=lambda registry, entry_id: [
                device for device in registry.devices.values()
                if device.config_entry_id == entry_id and getattr(device, "is_child", False)
            ],
        )
        modules = {
            "voluptuous": SimpleNamespace(
                Required=lambda key, **kwargs: key,
                Optional=lambda key, **kwargs: key,
                Schema=lambda schema: schema,
            ),
            "homeassistant": types.ModuleType("homeassistant"),
            "homeassistant.components": components,
            "homeassistant.components.http": SimpleNamespace(
                StaticPathConfig=lambda *args, **kwargs: (args, kwargs)
            ),
            "homeassistant.config_entries": SimpleNamespace(
                ConfigEntry=object, ConfigFlow=FakeFlow, OptionsFlow=FakeFlow,
            ),
            "homeassistant.core": SimpleNamespace(HomeAssistant=object),
            "homeassistant.helpers": types.ModuleType("homeassistant.helpers"),
            "homeassistant.helpers.device_registry": registry_module,
            "homeassistant.helpers.area_registry": SimpleNamespace(
                async_get=lambda hass: SimpleNamespace(async_list_areas=lambda: self.areas)
            ),
            "homeassistant.helpers.entity_registry": SimpleNamespace(
                async_get=lambda hass: SimpleNamespace(entities=self.entities)
            ),
            "homeassistant.helpers.storage": SimpleNamespace(Store=FakeStore),
            "homeassistant.helpers.selector": SimpleNamespace(
                SelectSelector=lambda config: config, SelectSelectorConfig=dict
            ),
            "homeassistant.loader": SimpleNamespace(
                async_get_integration=AsyncMock(return_value=SimpleNamespace(version="0.1.0"))
            ),
        }
        self.modules_patch = patch.dict(sys.modules, modules)
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        self.addCleanup(self.clear_component_modules)
        spec = importlib.util.spec_from_file_location(
            PACKAGE, COMPONENT / "__init__.py", submodule_search_locations=[str(COMPONENT)]
        )
        self.integration = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE] = self.integration
        spec.loader.exec_module(self.integration)
        self.flow_module = importlib.import_module(f"{PACKAGE}.config_flow")
        self.hass = SimpleNamespace(
            data={},
            http=SimpleNamespace(async_register_static_paths=AsyncMock()),
            config_entries=SimpleNamespace(
                async_entries=lambda domain: [entry for entry in self.entries if entry.domain == domain],
                async_update_entry=Mock(),
            ),
        )

    @staticmethod
    def clear_component_modules():
        for name in list(sys.modules):
            if name == PACKAGE or name.startswith(f"{PACKAGE}."):
                del sys.modules[name]

    def entry(self, entry_id, model=None):
        return SimpleNamespace(
            entry_id=entry_id, title="House", domain="better_heating",
            data={"model": model} if model else {}, options={},
            async_on_unload=Mock(), add_update_listener=Mock(return_value=lambda: None),
        )

    async def test_complete_flow_edit_and_multi_entry_lifecycle(self):
        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        self.assertEqual((await flow.async_step_user())["step_id"], "system")
        await flow.async_step_system({"name": "House"})
        await flow.async_step_menu({"action": "generators"})
        await flow.async_step_choose({"item": "__new__"})
        await flow.async_step_generator({"name": "Boiler", "kind": "central", "source": ""})
        await flow.async_step_menu({"action": "generators"})
        await flow.async_step_choose({"item": "__new__"})
        await flow.async_step_generator({"name": "Infrared", "kind": "decentral", "source": ""})
        generator_id = flow.model["generators"][0]["id"]
        decentral_id = flow.model["generators"][1]["id"]
        for name in ("Radiators", "Underfloor"):
            await flow.async_step_menu({"action": "circuits"})
            await flow.async_step_choose({"item": "__new__"})
            await flow.async_step_circuit({"name": name, "generator_id": generator_id, "source": ""})
        await flow.async_step_menu({"action": "zones"})
        await flow.async_step_choose({"item": "__new__"})
        circuit_ids = [item["id"] for item in flow.model["circuits"]]
        await flow.async_step_zone({
            "name": "Living", "area_ids": ["living", "kitchen"],
            "source_entity_ids": ["climate.living"], "circuit_ids": circuit_ids,
            "generator_ids": [decentral_id],
        })
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["step_id"], "confirm")
        self.assertEqual((await flow.async_step_confirm({"confirm": False}))["step_id"], "menu")
        result = await flow.async_step_confirm({"confirm": True})
        self.assertEqual(result["type"], "create_entry")
        model = result["data"]["model"]
        self.assertEqual(model["zones"][0]["circuit_ids"], circuit_ids)
        first = self.entry("one", model)
        second = self.entry("two", model)
        self.entries = [first, second]
        await self.integration.async_setup_entry(self.hass, first)
        await self.integration.async_setup_entry(self.hass, second)
        self.assertEqual(len(self.registry.devices), 12)
        self.assertEqual(self.register_panel.await_count, 1)
        self.assertEqual(self.register_command.call_count, 1)
        await self.integration.async_unload_entry(self.hass, first)
        self.remove_panel.assert_not_called()
        await self.integration.async_unload_entry(self.hass, second)
        self.remove_panel.assert_called_once()

        edit = self.flow_module.BetterHeatingOptionsFlow()
        edit.hass, edit.config_entry = self.hass, first
        await edit.async_step_init()
        await edit.async_step_menu({"action": "generators"})
        await edit.async_step_choose({"item": generator_id})
        await edit.async_step_generator({"name": "New boiler name", "kind": "central", "source": ""})
        await edit.async_step_menu({"action": "finish"})
        edited = (await edit.async_step_confirm({"confirm": True}))["data"]
        self.assertEqual(edited["model"]["generators"][0]["id"], generator_id)
        first.options = edited
        await self.integration._async_options_updated(self.hass, first)
        self.assertEqual(len(self.registry.devices), 12)
        self.assertIn("New boiler name", [device.name for device in self.registry.devices.values()])
        first.options["model"]["zones"].clear()
        await self.integration._async_options_updated(self.hass, first)
        self.assertEqual(len(self.registry.devices), 11)
        self.assertEqual(len(self.registry.removed), 1)
        self.assertEqual(
            len([device for device in self.registry.devices.values() if device.config_entry_id == "two"]),
            6,
        )

    async def test_invalid_relations_are_not_saved(self):
        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        await flow.async_step_user({"name": "House"})
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["errors"]["base"], "incomplete")
        flow.model = {
            "name": "House",
            "generators": [{"id": "g", "name": "Boiler", "kind": "central", "source": ""}],
            "circuits": [{"id": "c", "name": "Circuit", "generator_id": "g", "source": ""}],
            "zones": [{"id": "z", "name": "Zone", "area_ids": [], "source_entity_ids": [],
                       "circuit_ids": ["deleted"], "generator_ids": []}],
        }
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["errors"]["base"], "invalid_relationship")
        flow.model["zones"][0]["circuit_ids"] = ["c"]
        self.assertIsNone(self.flow_module.validate_model(flow.model))
        flow.model["circuits"][0]["generator_id"] = "deleted"
        self.assertEqual(self.flow_module.validate_model(flow.model), "invalid_relationship")

    async def test_discovery_areas_and_bsblan_children(self):
        self.areas = [SimpleNamespace(id="bedroom", name="Bedroom"), SimpleNamespace(id="living", name="Living")]
        self.entries = [SimpleNamespace(entry_id="bsb", domain="bsblan", title="Boiler")]
        self.registry.devices = {
            "controller": SimpleNamespace(id="controller", config_entry_id="bsb", identifiers={("bsblan", "mac")}, name="Controller", name_by_user=None, area_id="living"),
            "circuit": SimpleNamespace(id="circuit", config_entry_id="bsb", identifiers={("bsblan", "mac-circuit-1")}, name=None, name_by_user=None, is_child=True),
            "water": SimpleNamespace(id="water", config_entry_id="bsb", identifiers={("bsblan", "mac-water-heater")}, name="Water", name_by_user=None),
        }
        def entity(entity_id, platform, domain, area_id=None, device_id=None):
            return SimpleNamespace(entity_id=entity_id, platform=platform, domain=domain, area_id=area_id,
                                   device_id=device_id, name=None, original_name=None, disabled_by=None)
        self.entities.update({
            "bt": entity("climate.bed", "better_thermostat", "climate", "bedroom", "controller"),
            "tc": entity("sensor.dew", "thermal_comfort", "sensor", device_id="controller"),
            "unassigned": entity("sensor.comfort", "thermal_comfort", "sensor"),
            "other": entity("sensor.other", "other", "sensor"),
        })
        areas, unassigned = self.integration.discover_areas(self.hass)
        self.assertEqual(areas[0]["sources"][0]["entity_id"], "climate.bed")
        self.assertEqual(areas[1]["sources"][0]["entity_id"], "sensor.dew")
        self.assertEqual(unassigned[0]["entity_id"], "sensor.comfort")
        controllers, circuits = self.integration.discover_bsblan(self.hass)
        self.assertEqual([device["id"] for device in controllers], ["controller"])
        self.assertEqual([device["id"] for device in circuits], ["circuit"])

    async def test_legacy_selection_and_removed_device(self):
        entry = self.entry("legacy")
        self.storage["better_heating.onboarding.legacy"] = {"area_ids": ["old-area"]}
        flow = self.flow_module.BetterHeatingOptionsFlow()
        flow.hass, flow.config_entry = self.hass, entry
        await flow.async_step_init()
        self.assertEqual(flow.legacy_area_ids, ["old-area"])
        await self.integration.async_remove_entry(self.hass, entry)
        self.assertEqual(self.storage, {})
