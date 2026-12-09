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
                EntitySelector=lambda config: {"type": "entity", **config},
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
            states=SimpleNamespace(get=lambda entity_id: None, async_all=lambda: []),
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
        self.assertEqual((await flow.async_step_zone({
            "name": "Living", "area_ids": ["living", "kitchen"],
            "circuit_ids": circuit_ids,
            "generator_ids": [decentral_id],
        }))["step_id"], "zone_devices")
        self.assertEqual((await flow.async_step_zone_devices({"device_ids": []}))["step_id"], "zone_entities")
        await flow.async_step_zone_entities({"thermostat": "climate.living"})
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

    async def test_bsb_lan_group_selection_is_optional_and_stored(self):
        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        flow._initialize()
        self.assertEqual(flow.model["bsb_lan"], {"controller_id": "", "groups": []})
        with patch.object(
            self.flow_module,
            "discover_bsblan",
            return_value=(
                [{"id": "controller-id", "name": "Boiler controller"}],
                [],
            ),
        ):
            form = await flow.async_step_bsb_lan()
            self.assertEqual(form["step_id"], "bsb_lan")
            schema = form["data_schema"]
            group_choices = schema["groups"]["options"]
            self.assertTrue(any(option["value"] == "hk2_observe" for option in group_choices))
            self.assertTrue(any(option["value"] == "dhw_observe" for option in group_choices))
            self.assertEqual(
                [option["value"] for option in schema["controller_id"]["options"] if option["value"]],
                ["controller-id"],
            )
            await flow.async_step_bsb_lan({
                "controller_id": "controller-id",
                "groups": ["generator_observe", "hk1_analysis"],
            })
        self.assertEqual(flow.model["bsb_lan"], {
            "controller_id": "controller-id",
            "groups": ["generator_observe", "hk1_analysis"],
        })

    async def test_bsb_lan_catalog_groups_default_disabled_and_exclude_service_parameters(self):
        catalog = importlib.import_module(f"{PACKAGE}.bsb_lan_presets")
        self.assertEqual(len({group.id for group in catalog.PARAMETER_GROUPS}), len(catalog.PARAMETER_GROUPS))
        self.assertTrue(all(not group.default_enabled for group in catalog.PARAMETER_GROUPS))
        self.assertTrue(all(not group.writable or group.kind == "control" for group in catalog.PARAMETER_GROUPS))
        parameters = {parameter for group in catalog.PARAMETER_GROUPS for parameter in group.parameters}
        self.assertTrue(parameters.isdisjoint(catalog.EXCLUDED_PARAMETERS))
        self.assertEqual(
            catalog.detect_components({8000, 8001, 8830}),
            {"hk1", "hk2", "dhw"},
        )
        self.assertEqual(
            {group.id for group in catalog.groups_for_components({"hk1"})},
            {
                "hk1_observe", "hk1_analysis", "hk1_mode_control", "hk1_setpoint_control",
                "hk1_curve_control", "hk1_flow_limit_control", "hk1_external_room",
            },
        )

    async def test_incomplete_models_and_unlinked_items_are_saved(self):
        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        await flow.async_step_user({"name": "House"})
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["step_id"], "confirm")
        await flow.async_step_menu({"action": "circuits"})
        await flow.async_step_choose({"item": "__new__"})
        await flow.async_step_circuit({"name": "Unlinked"})
        self.assertEqual(flow.model["circuits"][0]["generator_id"], "")
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["step_id"], "confirm")
        flow.model = {
            "name": "House",
            "generators": [{"id": "g", "name": "Boiler", "kind": "central", "source": ""}],
            "circuits": [{"id": "c", "name": "Circuit", "generator_id": "g", "source": ""}],
            "zones": [{"id": "z", "name": "Zone", "area_ids": [], "source_entity_ids": [],
                       "circuit_ids": ["deleted"], "generator_ids": []}],
        }
        self.assertEqual((await flow.async_step_menu({"action": "finish"}))["step_id"], "confirm")
        self.assertIn("deleted (missing)", flow._summary())
        self.assertIsNone(self.flow_module.validate_model(flow.model))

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

    async def test_discovery_recognizes_bsblan_mqtt_entities_and_not_generic_mqtt(self):
        self.registry.devices = {
            "mqtt-controller": SimpleNamespace(
                id="mqtt-controller",
                name="BSB-LAN Boiler",
                name_by_user=None,
                manufacturer="BSB-LAN",
                model="MQTT",
                identifiers={("mqtt", "boiler")},
            ),
            "generic": SimpleNamespace(
                id="generic",
                name="MQTT device",
                name_by_user=None,
                manufacturer="Acme",
                model="Sensor",
                identifiers={("mqtt", "generic")},
            ),
        }
        self.entities.update({
            "bsb-param": SimpleNamespace(
                entity_id="sensor.boiler_8310",
                platform="mqtt",
                domain="sensor",
                device_id="mqtt-controller",
                unique_id="S8310_0",
                name="Boiler temperature",
            ),
            "generic-mqtt": SimpleNamespace(
                entity_id="sensor.generic",
                platform="mqtt",
                domain="sensor",
                device_id="generic",
                unique_id="temperature",
                name="Temperature",
            ),
            "unrelated-parameter": SimpleNamespace(
                entity_id="sensor.boiler_8310",
                platform="mqtt",
                domain="sensor",
                device_id="generic",
                unique_id="S8310_0",
                name="Boiler temperature",
            ),
        })
        controllers, _ = self.integration.discover_bsblan(self.hass)
        self.assertEqual(
            [(device["id"], device["source_type"]) for device in controllers],
            [("mqtt-controller", "mqtt")],
        )

    async def test_zone_discovery_is_area_filtered_and_suggestions_are_ranked(self):
        self.areas = [SimpleNamespace(id="bedroom", name="Bedroom"), SimpleNamespace(id="living", name="Living")]
        self.registry.devices = {
            "bt": SimpleNamespace(id="bt", name="Thermostat", name_by_user=None, area_id="bedroom"),
            "tc": SimpleNamespace(id="tc", name="Comfort", name_by_user=None, area_id="living"),
        }
        def entity(entity_id, platform, domain, device, area, unique_id, device_class=None):
            return SimpleNamespace(
                entity_id=entity_id, platform=platform, domain=domain, area_id=area,
                device_id=device, name=entity_id, original_name=None, disabled_by=None,
                unique_id=unique_id, device_class=device_class,
            )
        self.entities.update({
            "climate.bed": entity("climate.bed", "better_thermostat", "climate", "bt", None, "bt"),
            "sensor.room_temp": entity("sensor.room_temp", "other", "sensor", "bt", None, "temp", "temperature"),
            "sensor.room_humidity": entity("sensor.room_humidity", "other", "sensor", "bt", None, "humidity", "humidity"),
            "sensor.dew": entity("sensor.dew", "thermal_comfort", "sensor", "tc", "bedroom", "tcdew_point", "temperature"),
            "sensor.dew_living": entity("sensor.dew_living", "thermal_comfort", "sensor", "tc", None, "tc2dew_point", "temperature"),
            "sensor.manual": entity("sensor.manual", "other", "sensor", None, "bedroom", "manual", "temperature"),
            "sensor.outside": entity("sensor.outside", "other", "sensor", None, "living", "outside", "temperature"),
        })
        climate_state = SimpleNamespace(attributes={
            "current_temperature": 20.5, "current_humidity": 45,
        })
        self.hass.states.get = lambda entity_id: (
            climate_state if entity_id == "climate.bed" else None
        )
        discovered_areas, _ = self.integration.discover_areas(self.hass)
        self.assertEqual(
            {area["id"]: [source["entity_id"] for source in area["sources"]] for area in discovered_areas},
            {
                "bedroom": ["climate.bed", "sensor.dew"],
                "living": ["sensor.dew_living"],
            },
        )
        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        await flow.async_step_user({"name": "House"})
        await flow.async_step_menu({"action": "zones"})
        zone_form = await flow.async_step_choose({"item": "__new__"})
        labels = [option["label"] for option in zone_form["data_schema"]["area_ids"]["options"]]
        self.assertIn("Bedroom — Better Thermostat, Thermal Comfort found", labels)
        self.assertIn("Living — Thermal Comfort found", labels)
        devices = await flow.async_step_zone({"name": "Bedroom", "area_ids": ["bedroom"]})
        self.assertEqual(
            {option["value"] for option in devices["data_schema"]["device_ids"]["options"]},
            {"bt", "tc"},
        )
        entities = await flow.async_step_zone_devices({"device_ids": ["bt"]})
        thermostat = entities["data_schema"]["thermostat"]
        self.assertEqual(thermostat["type"], "entity")
        self.assertTrue(thermostat["multiple"])
        self.assertIn("climate.bed", thermostat["include_entities"])
        self.assertEqual(thermostat["filter"], [{"domain": "climate"}])
        room_temperature = entities["data_schema"]["room_temperature"]
        self.assertEqual(room_temperature["filter"], [
            {"domain": "sensor", "device_class": "temperature"},
            {"domain": "climate"},
        ])
        self.assertEqual(room_temperature["include_entities"], ["climate.bed", "sensor.manual", "sensor.room_temp"])
        self.assertEqual(entities["data_schema"]["humidity"]["filter"], [
            {"domain": "sensor", "device_class": "humidity"},
            {"domain": "climate"},
        ])
        self.assertEqual(entities["data_schema"]["humidity"]["include_entities"], ["climate.bed", "sensor.room_humidity"])
        self.assertEqual(entities["data_schema"]["dew_point"]["include_entities"], ["sensor.dew"])
        await flow.async_step_zone_entities({
            "thermostat": ["climate.bed"],
            "room_temperature": ["sensor.room_temp", "sensor.manual"],
            "humidity": ["sensor.room_humidity"],
            "dew_point": ["sensor.dew"],
        })
        self.assertEqual(flow.model["zones"][0]["entities"]["room_temperature"], ["sensor.room_temp", "sensor.manual"])

    async def test_outdoor_sources_include_weather_and_suggest_bsblan_temperature(self):
        state = SimpleNamespace(attributes={"temperature": 7.5, "humidity": 82})
        self.hass.states.get = lambda entity_id: state if entity_id == "weather.home" else None

        def entity(entity_id, platform, domain, device_class=None, unique_id=""):
            return SimpleNamespace(
                entity_id=entity_id, platform=platform, domain=domain, area_id=None,
                device_id=None, name=entity_id, original_name=None, disabled_by=None,
                unique_id=unique_id, device_class=device_class,
            )

        self.entities.update({
            "bsblan": entity(
                "sensor.boiler_outdoor_temperature", "bsblan", "sensor",
                "temperature", "outdoor_temperature",
            ),
            "weather": entity("weather.home", "met", "weather"),
            "humidity": entity("sensor.outdoor_humidity", "other", "sensor", "humidity"),
            "indoor": entity("sensor.indoor_temperature", "other", "sensor", "temperature"),
        })
        discovered = {item["entity_id"]: item for item in self.integration.discover_entities(self.hass)}
        self.assertTrue(discovered["weather.home"]["has_weather_temperature"])
        self.assertTrue(discovered["weather.home"]["has_weather_humidity"])

        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        await flow.async_step_user({"name": "House"})
        form = await flow.async_step_menu({"action": "outdoor"})
        self.assertEqual(form["step_id"], "outdoor")
        temperature = form["data_schema"]["temperature"]
        humidity = form["data_schema"]["humidity"]
        self.assertEqual(temperature["filter"], [
            {"domain": "sensor", "device_class": "temperature"},
            {"domain": "weather"},
        ])
        self.assertEqual(
            set(temperature["include_entities"]),
            {
                "sensor.boiler_outdoor_temperature",
                "sensor.indoor_temperature",
                "weather.home",
            },
        )
        self.assertEqual(set(humidity["include_entities"]), {
            "sensor.outdoor_humidity", "weather.home",
        })
        bsblan_sensor = discovered["sensor.boiler_outdoor_temperature"]
        self.assertTrue(self.flow_module._is_outdoor_bsblan_sensor(bsblan_sensor))
        await flow.async_step_outdoor({
            "temperature": ["sensor.boiler_outdoor_temperature", "weather.home"],
            "humidity": ["weather.home"],
        })
        self.assertEqual(flow.model["outdoor"], {
            "temperature": ["sensor.boiler_outdoor_temperature", "weather.home"],
            "humidity": ["weather.home"],
        })
        self.assertIn(
            "Outdoor conditions: temperature: sensor.boiler_outdoor_temperature, weather.home",
            flow._summary(),
        )

    async def test_old_zone_sources_are_preserved(self):
        old = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Old", "area_ids": ["missing"],
                       "source_entity_ids": ["climate.old"], "circuit_ids": [], "generator_ids": []}],
        }
        entry = self.entry("legacy", old)
        flow = self.flow_module.BetterHeatingOptionsFlow()
        flow.hass, flow.config_entry = self.hass, entry
        await flow.async_step_init()
        await flow.async_step_menu({"action": "zones"})
        await flow.async_step_choose({"item": "z"})
        await flow.async_step_zone({"name": "Old", "area_ids": ["missing"]})
        await flow.async_step_zone_devices({"device_ids": []})
        await flow.async_step_zone_entities({})
        self.assertEqual(flow.model["zones"][0]["source_entity_ids"], ["climate.old"])
        await flow.async_step_menu({"action": "zones"})
        await flow.async_step_choose({"item": "z"})
        await flow.async_step_zone({"name": "Old", "area_ids": ["missing"]})
        await flow.async_step_zone_devices({"device_ids": []})
        await flow.async_step_zone_entities({"legacy_sources": []})
        self.assertEqual(flow.model["zones"][0]["source_entity_ids"], [])

    async def test_dashboard_returns_only_entities_from_linked_devices_and_selected_sources(self):
        model = {
            "name": "House",
            "outdoor": {
                "temperature": ["sensor.outside"],
                "humidity": ["weather.outside"],
            },
            "generators": [{"id": "g", "name": "Boiler", "kind": "central", "source": "bsb"}],
            "circuits": [],
            "zones": [{"id": "z", "name": "Zone", "area_ids": [], "circuit_ids": [],
                       "generator_ids": [], "device_ids": ["bt"], "source_entity_ids": [],
                       "entities": {"humidity": "sensor.manual"}}],
        }
        self.entries = [self.entry("one", model)]
        for entity_id, device_id in [
            ("sensor.outside", "bsb"), ("climate.room", "bt"),
            ("sensor.manual", None), ("sensor.unrelated", "other"),
            ("weather.outside", None),
        ]:
            self.entities[entity_id] = SimpleNamespace(
                entity_id=entity_id, device_id=device_id,
                platform="other", domain=entity_id.split(".")[0], name=None,
                original_name=None, disabled_by=None, area_id=None,
            )
        self.registry.devices["bt"] = SimpleNamespace(id="bt", name="Room", name_by_user=None)
        connection = Mock()
        await self.integration.websocket_systems(self.hass, connection, {"id": 1})
        payload = connection.send_result.call_args.args[1]
        self.assertEqual(
            {entity["entity_id"] for entity in payload["entities"]},
            {"sensor.outside", "weather.outside", "climate.room", "sensor.manual"},
        )
        self.assertEqual(payload["zone_devices"], [{"id": "bt", "name": "Room"}])

    async def test_legacy_selection_and_removed_device(self):
        entry = self.entry("legacy")
        self.storage["better_heating.onboarding.legacy"] = {"area_ids": ["old-area"]}
        flow = self.flow_module.BetterHeatingOptionsFlow()
        flow.hass, flow.config_entry = self.hass, entry
        await flow.async_step_init()
        self.assertEqual(flow.legacy_area_ids, ["old-area"])
        await self.integration.async_remove_entry(self.hass, entry)
        self.assertEqual(self.storage, {})
