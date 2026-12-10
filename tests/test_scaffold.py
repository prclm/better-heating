"""Focused tests using stand-ins for Home Assistant's registry and flow APIs."""

import importlib
import importlib.util
import sys
import tempfile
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


class FakeRepairsFlow(FakeFlow):
    def async_create_entry(self, *, data):
        return {"type": "create_entry", "data": data}

    def async_abort(self, *, reason):
        return {"type": "abort", "reason": reason}


class FakeEntity:
    async def async_added_to_hass(self):
        pass

    def async_on_remove(self, callback):
        self.remove_callback = callback

    def async_write_ha_state(self):
        pass


class FakeSensorEntity(FakeEntity):
    pass


class FakeNumberEntity(FakeEntity):
    pass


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
        self.issues = {}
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

            async def async_save(self, data):
                storage[self.key] = data

            async def async_remove(self):
                storage.pop(self.key, None)

        def update_area(area_id, **kwargs):
            area = next(area for area in self.areas if area.id == area_id)
            for key, value in kwargs.items():
                setattr(area, key, value)
            return area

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
            "probatio": SimpleNamespace(
                Required=lambda key, **kwargs: key,
                Optional=lambda key, **kwargs: key,
                Schema=lambda schema: schema,
            ),
            "homeassistant": types.ModuleType("homeassistant"),
            "homeassistant.components": components,
            "homeassistant.components.http": SimpleNamespace(
                StaticPathConfig=lambda *args, **kwargs: (args, kwargs)
            ),
            "homeassistant.components.sensor": SimpleNamespace(
                SensorDeviceClass=SimpleNamespace(TIMESTAMP="timestamp"), SensorEntity=FakeSensorEntity,
            ),
            "homeassistant.components.number": SimpleNamespace(
                NumberEntity=FakeNumberEntity, NumberMode=SimpleNamespace(BOX="box"),
            ),
            "homeassistant.components.repairs": SimpleNamespace(RepairsFlow=FakeRepairsFlow),
            "homeassistant.config_entries": SimpleNamespace(
                ConfigEntry=object, ConfigFlow=FakeFlow, OptionsFlow=FakeFlow,
            ),
            "homeassistant.const": SimpleNamespace(
                Platform=SimpleNamespace(SENSOR="sensor", NUMBER="number"),
            ),
            "homeassistant.core": SimpleNamespace(HomeAssistant=object, callback=lambda fn: fn),
            "homeassistant.exceptions": SimpleNamespace(
                HomeAssistantError=type("HomeAssistantError", (Exception,), {}),
                Unauthorized=type("Unauthorized", (Exception,), {}),
            ),
            "homeassistant.helpers": types.ModuleType("homeassistant.helpers"),
            "homeassistant.helpers.device_registry": registry_module,
            "homeassistant.helpers.area_registry": SimpleNamespace(
                async_get=lambda hass: SimpleNamespace(
                    async_list_areas=lambda: self.areas,
                    async_get_area=lambda area_id: next(
                        (area for area in self.areas if area.id == area_id), None
                    ),
                    async_update=update_area,
                )
            ),
            "homeassistant.helpers.entity": SimpleNamespace(
                Entity=FakeEntity, EntityCategory=SimpleNamespace(CONFIG="config", DIAGNOSTIC="diagnostic"),
            ),
            "homeassistant.helpers.entity_registry": SimpleNamespace(
                async_get=lambda hass: SimpleNamespace(entities=self.entities)
            ),
            "homeassistant.helpers.storage": SimpleNamespace(Store=FakeStore),
            "homeassistant.helpers.event": SimpleNamespace(
                async_track_point_in_utc_time=lambda hass, callback, when: lambda: None,
                async_track_time_interval=lambda hass, callback, interval: lambda: None,
                async_track_state_change_event=lambda hass, entities, callback: lambda: None,
            ),
            "homeassistant.helpers.issue_registry": SimpleNamespace(
                async_get=lambda hass: SimpleNamespace(issues=self.issues),
                async_create_issue=lambda hass, domain, issue_id, **kwargs: self.issues.update({
                    (domain, issue_id): kwargs
                }),
                async_delete_issue=lambda hass, domain, issue_id: self.issues.pop((domain, issue_id), None),
                IssueSeverity=SimpleNamespace(WARNING="warning"),
            ),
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
            async_add_executor_job=AsyncMock(side_effect=lambda func: func()),
            config_entries=SimpleNamespace(
                async_entries=lambda domain: [entry for entry in self.entries if entry.domain == domain],
                async_update_entry=Mock(),
                async_reload=AsyncMock(),
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(return_value=True),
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

    async def test_panel_module_version_tracks_frontend_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "panel.js"
            with patch.object(self.integration, "FRONTEND_DIR", Path(directory)):
                path.write_text("first", encoding="utf-8")
                first = self.integration._panel_digest()
                path.write_text("second", encoding="utf-8")
                self.assertNotEqual(first, self.integration._panel_digest())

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
        self.assertEqual(
            self.register_panel.await_args.kwargs["module_url"],
            f'{self.integration.PANEL_STATIC_URL}/panel.js?v=0.1.0-{self.integration._panel_digest()}',
        )
        self.assertEqual(self.register_command.call_count, 3)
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

    async def test_renaming_updates_title_before_a_single_reload(self):
        model = {"name": "New name", "generators": [], "circuits": [], "zones": []}
        entry = self.entry("one", model)
        self.entries = [entry]
        await self.integration._async_options_updated(self.hass, entry)
        self.hass.config_entries.async_update_entry.assert_called_once_with(entry, title="New name")
        self.hass.config_entries.async_reload.assert_not_awaited()
        entry.title = "New name"
        await self.integration._async_options_updated(self.hass, entry)
        self.hass.config_entries.async_reload.assert_awaited_once_with("one")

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
        self.areas = [
            SimpleNamespace(id="bedroom", name="Bedroom", temperature_entity_id="sensor.manual",
                            humidity_entity_id=None),
            SimpleNamespace(id="living", name="Living"),
        ]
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
        defaults = {}
        def capture_default(key, **kwargs):
            defaults[key] = kwargs.get("default")
            return key
        with patch.object(self.flow_module.probatio, "Optional", side_effect=capture_default):
            entities = await flow.async_step_zone_devices({"device_ids": ["bt"]})
        self.assertEqual(defaults["room_temperature"], ["sensor.manual"])
        self.assertEqual(defaults["humidity"], [])
        self.assertEqual(defaults["thermostat"], ["climate.bed"])
        self.assertEqual(defaults["dew_point"], ["sensor.dew"])
        self.assertIn("Bedroom: humidity", entities["description_placeholders"]["missing_area_sensors"])
        flow.zone_draft["entities"] = {"room_temperature": [], "thermostat": []}
        defaults.clear()
        with patch.object(self.flow_module.probatio, "Optional", side_effect=capture_default):
            await flow.async_step_zone_entities()
        self.assertEqual(defaults["room_temperature"], [])
        self.assertEqual(defaults["thermostat"], [])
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

    async def test_outdoor_sources_separate_weather_and_suggest_bsblan_temperature(self):
        state = SimpleNamespace(attributes={"temperature": 7.5, "humidity": 82})
        self.hass.states.get = lambda entity_id: (
            state if entity_id == "weather.home" else
            SimpleNamespace(attributes={}) if entity_id == "sensor.indoor_temperature" else None
        )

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
        self.assertEqual(discovered["sensor.indoor_temperature"]["device_class"], "temperature")

        flow = self.flow_module.BetterHeatingConfigFlow()
        flow.hass = self.hass
        await flow.async_step_user({"name": "House"})
        form = await flow.async_step_menu({"action": "outdoor"})
        self.assertEqual(form["step_id"], "outdoor")
        temperature = form["data_schema"]["temperature"]
        humidity = form["data_schema"]["humidity"]
        self.assertEqual(temperature["filter"], [
            {"domain": "sensor", "device_class": "temperature"},
        ])
        self.assertEqual(
            set(temperature["include_entities"]),
            {
                "sensor.boiler_outdoor_temperature",
                "sensor.indoor_temperature",
            },
        )
        self.assertEqual(set(humidity["include_entities"]), {
            "sensor.outdoor_humidity",
        })
        self.assertEqual(form["data_schema"]["weather"]["include_entities"], ["weather.home"])
        bsblan_sensor = discovered["sensor.boiler_outdoor_temperature"]
        self.assertTrue(self.flow_module._is_outdoor_bsblan_sensor(bsblan_sensor))
        await flow.async_step_outdoor({
            "temperature": ["sensor.boiler_outdoor_temperature", "weather.home"],
            "humidity": ["weather.home"],
        })
        self.assertEqual(flow.model["outdoor"], {
            "temperature": ["sensor.boiler_outdoor_temperature"],
            "humidity": [], "pressure": [], "wind_speed": [], "weather": ["weather.home"],
        })
        self.assertIn(
            "Outdoor conditions: temperature: sensor.boiler_outdoor_temperature, weather: weather.home",
            flow._summary(),
        )

    async def test_old_outdoor_weather_selection_is_retained_when_editing(self):
        entry = self.entry("legacy", {
            "name": "Home", "generators": [], "circuits": [], "zones": [],
            "outdoor": {"temperature": ["sensor.outdoor", "weather.home"],
                        "humidity": ["weather.home"]},
        })
        flow = self.flow_module.BetterHeatingOptionsFlow()
        flow.hass, flow.config_entry = self.hass, entry
        await flow.async_step_init()
        defaults = {}
        def capture_default(key, **kwargs):
            defaults[key] = kwargs.get("default")
            return key
        with patch.object(self.flow_module.probatio, "Optional", side_effect=capture_default):
            await flow.async_step_outdoor()
        self.assertEqual(defaults["temperature"], ["sensor.outdoor"])
        self.assertEqual(defaults["weather"], ["weather.home"])
        self.assertEqual(defaults["humidity"], [])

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

    async def test_live_calibration_persists_and_only_saves_confirmed_area_sensors(self):
        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one", "two"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one"),
            SimpleNamespace(id="two", name="Two", temperature_entity_id="sensor.two"),
        ]
        states = {}
        for entity_id, value in (("sensor.one", 20), ("sensor.two", 22), ("sensor.extra", 20)):
            self.entities[entity_id] = SimpleNamespace(
                entity_id=entity_id, platform="mqtt", domain="sensor", area_id=None,
                device_id=None, name=entity_id, original_name=None, disabled_by=None,
                unique_id=entity_id, device_class="temperature",
            )
            states[entity_id] = SimpleNamespace(state=str(value), attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            })
        self.hass.states.get = states.get
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", False)
        await manager.refresh_live("one")
        self.assertEqual(len(manager.view("one")["session"]["readings"]), 2)
        await manager.live_participant("one", "sensor.extra", "temperature", True)
        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
        await manager.refresh_live("one")
        session = manager.view("one")["session"]
        self.assertFalse(session["confirmations"]["temperature:sensor.one"])
        self.assertFalse(session["confirmations"]["temperature:sensor.extra"])
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        await manager.live_confirm("one", "sensor.two", "temperature", True)
        states["sensor.two"].state = "unavailable"
        await manager.live_reference("one", "temperature", "manual", 21, "°C", None, 0.1)
        await manager.refresh_live("one")
        states["sensor.two"].state = "22"
        await manager.refresh_live("one")
        self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.two"])
        reloaded = self.integration.CalibrationManager(self.hass, manager.get_model)
        await reloaded.load()
        self.assertEqual(reloaded.view("one")["session"]["phase"], "live")
        await reloaded.live_confirm("one", "sensor.one", "temperature", True)
        await reloaded.live_participant("one", "sensor.two", "temperature", False)
        incomplete = await reloaded.finish_live("one")
        self.assertEqual(incomplete, [{"zone_id": "z", "area_id": "two", "category": "temperature"}])
        self.assertIn("last", reloaded.group("one", "z", "one", "temperature"))
        self.assertNotIn("last", reloaded.group("one", "z", "two", "temperature"))

    async def test_live_mean_reference_is_a_persisted_snapshot(self):
        from copy import deepcopy

        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one", "two"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one",
                            humidity_entity_id="sensor.humidity_one"),
            SimpleNamespace(id="two", name="Two", temperature_entity_id="sensor.two",
                            humidity_entity_id="sensor.humidity_two"),
        ]
        states = {
            "sensor.one": SimpleNamespace(state="20", attributes={"unit_of_measurement": "°C"}),
            "sensor.two": SimpleNamespace(state="71.6", attributes={"unit_of_measurement": "°F"}),
            "sensor.humidity_one": SimpleNamespace(state="40", attributes={"unit_of_measurement": "%"}),
            "sensor.humidity_two": SimpleNamespace(state="50", attributes={"unit_of_measurement": "%"}),
            "sensor.extra": SimpleNamespace(state="30", attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            }),
        }
        self.hass.states.get = states.get
        self.hass.states.async_all = lambda: [
            SimpleNamespace(entity_id="sensor.extra", name="Extra", **vars(states["sensor.extra"])),
        ]
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        original_save = manager.store.async_save
        async def save_copy(data):
            await original_save(deepcopy(data))
        with patch.object(manager.store, "async_save", AsyncMock(side_effect=save_copy)):
            await manager.begin_live("one", False)
            await manager.refresh_live("one")
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["temperature"], 21)
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["humidity"], 45)
            states["sensor.one"].state = "21"
            states["sensor.humidity_one"].state = "44"
            await manager.refresh_live("one")
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["temperature"], 21)
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["humidity"], 45)
            await manager.live_participant("one", "sensor.extra", "temperature", True)
            await manager.live_participant("one", "sensor.two", "temperature", False)
            states["sensor.humidity_two"].state = "unavailable"
            await manager.refresh_live("one")
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["temperature"], 21)
            self.assertAlmostEqual(manager.view("one")["session"]["targets"]["humidity"], 45)
            restarted = self.integration.CalibrationManager(self.hass, manager.get_model)
            await restarted.load()
            await restarted.refresh_live("one")
            self.assertAlmostEqual(restarted.view("one")["session"]["targets"]["temperature"], 21)
            await restarted.live_reference("one", "temperature", "mean", None, "°C", None, 0.1)
            await restarted.refresh_live("one")
            self.assertAlmostEqual(restarted.view("one")["session"]["targets"]["temperature"], 25.5)
            await restarted.live_participant("one", "sensor.extra", "temperature", False)
            await restarted.refresh_live("one")
            self.assertAlmostEqual(restarted.view("one")["session"]["targets"]["temperature"], 25.5)

    async def test_live_existing_mean_reference_uses_last_persisted_target(self):
        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one", "two"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one"),
            SimpleNamespace(id="two", name="Two", temperature_entity_id="sensor.two"),
        ]
        states = {
            "sensor.one": SimpleNamespace(state="25", attributes={"unit_of_measurement": "°C"}),
            "sensor.two": SimpleNamespace(state="unavailable", attributes={"unit_of_measurement": "°C"}),
        }
        self.hass.states.get = states.get
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", False)
        session = manager.data["session"]
        session["references"]["temperature"] = {"method": "mean", "reference": None, "unit": None, "master": None}
        session["targets"]["temperature"] = 20
        await manager.refresh_live("one")
        self.assertEqual(manager.view("one")["session"]["references"]["temperature"]["reference"], 20)
        self.assertEqual(manager.view("one")["session"]["results"][0]["target"], 20)

    async def test_live_single_sensor_requires_explicit_confirmation(self):
        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one")]
        self.entities["sensor.one"] = SimpleNamespace(
            entity_id="sensor.one", platform="mqtt", domain="sensor", area_id=None,
            device_id=None, name="Sensor", original_name=None, disabled_by=None,
            unique_id="sensor.one", device_class="temperature",
        )
        self.hass.states.get = lambda entity_id: SimpleNamespace(
            state="20", attributes={"unit_of_measurement": "°C", "device_class": "temperature"},
        ) if entity_id == "sensor.one" else None
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]

        await manager.begin_live("one", False)
        await manager.refresh_live("one")
        self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        incomplete = await manager.finish_live("one")
        self.assertEqual(incomplete, [{"zone_id": "z", "area_id": "one", "category": "temperature"}])
        self.assertNotIn("last", manager.group("one", "z", "one", "temperature"))

        await manager.begin_live("one", False)
        await manager.refresh_live("one")
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        await manager.refresh_live("one")
        self.assertTrue(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        self.assertEqual(await manager.finish_live("one"), [])
        self.assertIn("last", manager.group("one", "z", "one", "temperature"))

    async def test_live_confirmation_tracks_reading_and_area_assignment(self):
        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one", "two"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one"),
            SimpleNamespace(id="two", name="Two", temperature_entity_id=None),
        ]
        self.entities["sensor.one"] = SimpleNamespace(
            entity_id="sensor.one", platform="mqtt", domain="sensor", area_id=None,
            device_id=None, name="Sensor", original_name=None, disabled_by=None,
            unique_id="sensor.one", device_class="temperature",
        )
        state = SimpleNamespace(state="20", attributes={
            "unit_of_measurement": "°C", "device_class": "temperature",
        })
        self.hass.states.get = lambda entity_id: state if entity_id == "sensor.one" else None
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", False)
        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
        key = "temperature:sensor.one"

        for change, restore in (
            (lambda: setattr(state, "state", "21"), lambda: setattr(state, "state", "20")),
            (lambda: state.attributes.update(unit_of_measurement="°F"),
             lambda: state.attributes.update(unit_of_measurement="°C")),
            (lambda: setattr(state, "state", "unavailable"), lambda: setattr(state, "state", "20")),
            (lambda: setattr(self.areas[1], "temperature_entity_id", "sensor.one"),
             lambda: setattr(self.areas[1], "temperature_entity_id", None)),
        ):
            await manager.live_confirm("one", "sensor.one", "temperature", True)
            change()
            await manager.refresh_live("one")
            self.assertFalse(manager.view("one")["session"]["confirmations"][key])
            restore()
            await manager.refresh_live("one")
            self.assertFalse(manager.view("one")["session"]["confirmations"][key])

        await manager.live_confirm("one", "sensor.one", "temperature", True)
        state.state = "21"
        incomplete = await manager.finish_live("one")
        self.assertIn({"zone_id": "z", "area_id": "one", "category": "temperature"}, incomplete)
        self.assertNotIn("last", manager.group("one", "z", "one", "temperature"))

    async def test_live_criteria_changes_invalidate_only_affected_confirmations(self):
        from copy import deepcopy

        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one", "two"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one",
                            humidity_entity_id="sensor.humidity"),
            SimpleNamespace(id="two", name="Two", temperature_entity_id="sensor.two"),
        ]
        states = {
            "sensor.one": SimpleNamespace(state="68.9", attributes={"unit_of_measurement": "°F"}),
            "sensor.two": SimpleNamespace(state="20", attributes={"unit_of_measurement": "°C"}),
            "sensor.humidity": SimpleNamespace(state="50", attributes={"unit_of_measurement": "%"}),
        }
        self.hass.states.get = states.get
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", False)
        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 1)
        for entity, category in (("sensor.one", "temperature"), ("sensor.two", "temperature"),
                                 ("sensor.humidity", "humidity")):
            await manager.live_confirm("one", entity, category, True)

        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
        confirmations = manager.view("one")["session"]["confirmations"]
        self.assertFalse(confirmations["temperature:sensor.one"])
        self.assertTrue(confirmations["temperature:sensor.two"])
        self.assertTrue(confirmations["humidity:sensor.humidity"])
        restarted = self.integration.CalibrationManager(self.hass, manager.get_model)
        await restarted.load()
        self.assertFalse(restarted.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        incomplete = await restarted.finish_live("one")
        self.assertEqual(incomplete, [{"zone_id": "z", "area_id": "one", "category": "temperature"}])
        self.assertNotIn("last", restarted.group("one", "z", "one", "temperature"))

        await manager.cancel("one")
        await manager.begin_live("one", False)
        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
        self.assertTrue(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        await manager.live_reference("one", "temperature", "manual", 20.5, "°C", None, 0.1)
        self.assertTrue(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        await manager.live_reference("one", "temperature", "manual", 21, "°C", None, 0.1)
        self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        self.assertTrue(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        states["sensor.one"].state = "unavailable"
        await manager.live_reference("one", "temperature", "manual", 22, "°C", None, 0.1)
        states["sensor.one"].state = "68.9"
        await manager.refresh_live("one")
        self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        before = deepcopy(manager.data)
        with patch.object(manager.store, "async_save", AsyncMock(side_effect=OSError("disk full"))):
            with self.assertRaisesRegex(OSError, "disk full"):
                await manager.live_reference("one", "temperature", "manual", 23, "°C", None, 0.1)
        self.assertEqual(manager.data, before)

    async def test_live_telemetry_does_not_persist_every_update(self):
        from datetime import datetime, timedelta, timezone
        from copy import deepcopy

        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one")]
        self.entities["sensor.one"] = SimpleNamespace(
            entity_id="sensor.one", platform="mqtt", domain="sensor", area_id=None,
            device_id=None, name="Sensor", original_name=None, disabled_by=None,
            unique_id="sensor.one", device_class="temperature",
        )
        state = SimpleNamespace(state="20", attributes={"unit_of_measurement": "°C"},
                                last_updated=datetime.now(timezone.utc))
        self.hass.states.get = lambda entity_id: state if entity_id == "sensor.one" else None
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        original_save = manager.store.async_save
        async def save_copy(data):
            await original_save(deepcopy(data))
        with patch.object(manager.store, "async_save", AsyncMock(side_effect=save_copy)) as save:
            await manager.begin_live("one", False)
            await manager.live_reference("one", "temperature", "manual", 20, "°C", None, 0.1)
            await manager.live_confirm("one", "sensor.one", "temperature", True)
            restarted = self.integration.CalibrationManager(self.hass, manager.get_model)
            await restarted.load()
            await restarted.refresh_live("one")
            self.assertTrue(restarted.view("one")["session"]["confirmations"]["temperature:sensor.one"])
            save.reset_mock()
            state.last_updated += timedelta(seconds=1)
            await manager.refresh_live("one")
            self.assertTrue(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
            self.assertEqual(save.await_count, 0)
            for value in (20.01, 20.02, 20.03):
                state.state = str(value)
                state.last_updated += timedelta(seconds=1)
                await manager.refresh_live("one")
            self.assertEqual(save.await_count, 1)
            self.assertEqual(manager.view("one")["session"]["readings"][0]["value"], 20.03)
            self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])
            state.state = "20"
            await manager.refresh_live("one")
            restarted = self.integration.CalibrationManager(self.hass, manager.get_model)
            await restarted.load()
            await restarted.refresh_live("one")
            self.assertFalse(restarted.view("one")["session"]["confirmations"]["temperature:sensor.one"])
            self.assertTrue(await restarted.finish_live("one"))

    async def test_live_old_confirmation_without_reading_evidence_is_invalidated(self):
        model = {"name": "House", "generators": [], "circuits": [], "zones": [
            {"id": "z", "name": "Room", "area_ids": ["one"]},
        ]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="one", name="One", temperature_entity_id="sensor.one")]
        self.hass.states.get = lambda entity_id: SimpleNamespace(
            state="20", attributes={"unit_of_measurement": "°C"},
        ) if entity_id == "sensor.one" else None
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", False)
        await manager.live_confirm("one", "sensor.one", "temperature", True)
        manager.data["session"].pop("confirmed_readings")
        await manager.refresh_live("one")
        self.assertFalse(manager.view("one")["session"]["confirmations"]["temperature:sensor.one"])

    async def test_calibration_session_persists_and_only_marks_completed_groups(self):
        from datetime import timedelta

        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room", "room2"]}],
        }
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [
            SimpleNamespace(id="room", name="Room", temperature_entity_id="sensor.one"),
            SimpleNamespace(id="room2", name="Room 2", temperature_entity_id="sensor.two"),
        ]
        for entity_id in ("sensor.one", "sensor.two"):
            self.entities[entity_id] = SimpleNamespace(
                entity_id=entity_id, platform="mqtt", domain="sensor", area_id="room",
                device_id=None, name=entity_id, original_name=None, disabled_by=None,
                unique_id=entity_id, device_class="temperature",
            )
        states = {
            "sensor.one": SimpleNamespace(state="20", attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            }),
            "sensor.two": SimpleNamespace(state="21", attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            }),
        }
        self.hass.states.get = states.get
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.prepare("one", list(states))
        end = self.integration.CalibrationManager.__module__
        session_module = importlib.import_module(end)
        deadline = (session_module.utc_now() + timedelta(hours=1)).isoformat()
        await manager.start_timer("one", deadline)
        stale_token = manager._timer_token
        await manager.cancel("one")
        await manager.prepare("one", list(states))
        await manager.start_timer("one", deadline)
        await manager.capture(stale_token)
        self.assertEqual(manager.view("one")["session"]["phase"], "waiting")
        self.assertEqual(manager.view("one")["session"]["readings"], [])
        with patch.object(manager.store, "async_save", AsyncMock(side_effect=OSError("disk full"))):
            with self.assertLogs(session_module._LOGGER, level="ERROR"):
                await manager.capture(manager._timer_token)
        self.assertEqual(manager.view("one")["session"]["phase"], "missed")
        self.assertIn("Could not save", manager.view("one")["session"]["error"])
        await manager.start_timer("one", deadline)
        await manager.capture(manager._timer_token)
        await manager.set_reference("one", "temperature", "master", master="sensor.one")
        await manager.decide("one", "sensor.one", "correct")
        await manager.decide("one", "sensor.two", "ignored")
        await manager.set_reference("one", "temperature", "master", master="sensor.one")
        await manager.decide("one", "sensor.one", "correct")
        incomplete = await manager.finish("one")
        self.assertEqual(incomplete, [{"zone_id": "z", "area_id": "room2", "category": "temperature"}])
        self.assertIn("last", manager.view("one")["groups"]["z:room:temperature"])
        await manager.prepare("one", list(states))
        await manager.start_timer("one", deadline)
        await manager.capture()
        await manager.set_reference("one", "temperature", "manual", reference=20, unit="°C")
        await manager.decide("one", "sensor.one", "correct")
        await manager.decide("one", "sensor.two", "manual")
        with patch.object(manager.store, "async_save", AsyncMock(side_effect=OSError("disk full"))):
            with self.assertRaisesRegex(OSError, "disk full"):
                await manager.finish("one")
        self.assertEqual(manager.view("one")["session"]["phase"], "results")
        self.assertNotIn("z:room2:temperature", manager.view("one")["groups"])
        await manager.finish("one")
        self.assertIn("last", manager.view("one")["groups"]["z:room:temperature"])

    async def test_shared_entity_calibrates_its_valid_category(self):
        from datetime import timedelta

        model = {"name": "House", "generators": [], "circuits": [],
                 "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="room", name="Room", temperature_entity_id="sensor.shared",
                                      humidity_entity_id="sensor.shared")]
        state = SimpleNamespace(state="45", attributes={"unit_of_measurement": "%"})
        self.hass.states.get = lambda entity_id: state if entity_id == "sensor.shared" else None
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        session_module = importlib.import_module(manager.__class__.__module__)
        for category, value, unit, other in (
            ("humidity", "45", "%", "temperature"), ("temperature", "20", "°C", "humidity"),
        ):
            with self.subTest(category=category):
                state.state = value
                state.attributes["unit_of_measurement"] = unit
                await manager.prepare("one", ["sensor.shared"])
                self.assertEqual({item["category"] for item in manager.view("one")["session"]["participants"]},
                                 {"temperature", "humidity"})
                await manager.start_timer("one", (session_module.utc_now() + timedelta(hours=1)).isoformat())
                await manager.capture()
                await manager.set_reference("one", category, "manual", reference=float(value), unit=unit)
                await manager.decide("one", "sensor.shared", "correct")
                self.assertEqual(await manager.finish("one"), [
                    {"zone_id": "z", "area_id": "room", "category": other},
                ])
                self.assertIn("last", manager.view("one")["groups"][f"z:room:{category}"])

    async def test_ignored_sensor_is_excluded_from_comparisons(self):
        from datetime import timedelta

        model = {"name": "House", "generators": [], "circuits": [],
                 "zones": [{"id": "z", "name": "Room", "area_ids": ["one", "two", "bad"]}]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id=name, name=name, temperature_entity_id=f"sensor.{name}")
                      for name in ("one", "two", "bad")]
        states = {}
        for name, value in (("one", "20"), ("two", "22"), ("bad", "90")):
            entity_id = f"sensor.{name}"
            self.entities[entity_id] = SimpleNamespace(
                entity_id=entity_id, platform="mqtt", domain="sensor", area_id="room", device_id=None,
                name=name, original_name=None, disabled_by=None, unique_id=name, device_class="temperature",
            )
            states[entity_id] = SimpleNamespace(state=value, attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            })
        self.hass.states.get = states.get
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        session_module = importlib.import_module(manager.__class__.__module__)
        await manager.prepare("one", list(states))
        await manager.start_timer("one", (session_module.utc_now() + timedelta(hours=1)).isoformat())
        await manager.capture()
        await manager.decide("one", "sensor.bad", "ignored")
        await manager.set_reference("one", "temperature", "mean")
        session = manager.view("one")["session"]
        self.assertEqual({item["entity_id"] for item in session["results"]}, {"sensor.one", "sensor.two"})
        self.assertTrue(all(item["target"] == 21 for item in session["results"]))
        self.assertEqual(session["decisions"]["sensor.bad"], "ignored")
        with self.assertRaisesRegex(ValueError, "master"):
            await manager.set_reference("one", "temperature", "master", master="sensor.bad")
        await manager.decide("one", "sensor.one", "correct")
        await manager.decide("one", "sensor.bad", "include")
        session = manager.view("one")["session"]
        self.assertEqual(session["results"], [])
        self.assertEqual(session["decisions"], {})
        self.assertNotIn("temperature", session["references"])
        with self.assertRaisesRegex(ValueError, "not ignored"):
            await manager.decide("one", "sensor.bad", "include")
        await manager.set_reference("one", "temperature", "mean")
        self.assertTrue(all(item["target"] == 44 for item in manager.view("one")["session"]["results"]))
        await manager.decide("one", "sensor.bad", "ignored")
        await manager.set_reference("one", "temperature", "mean")
        await manager.decide("one", "sensor.one", "ignored")
        self.assertEqual(manager.view("one")["session"]["results"], [])
        self.assertEqual(len(await manager.finish("one")), 3)

    async def test_removing_entry_retains_learning_recovery_issue(self):
        import asyncio

        model = {"name": "House", "generators": [], "circuits": [],
                 "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}]}
        first, second = self.entry("one", model), self.entry("two", model)
        self.entries = [first, second]
        await self.integration.async_setup_entry(self.hass, first)
        await self.integration.async_setup_entry(self.hass, second)
        manager = self.hass.data["better_heating"]["calibration"]
        manager.data["entries"]["one"] = {"groups": {"z:room:temperature": {"interval": 30}}}
        manager.data["session"] = {"entry_id": "one", "phase": "preparation", "learning_switches": [
            {"entity_id": "switch.paused", "status": "paused", "original": "off"},
        ]}
        await manager.lock.acquire()
        removal = asyncio.create_task(self.integration.async_remove_entry(self.hass, first))
        await asyncio.sleep(0)
        self.assertFalse(removal.done())
        manager.lock.release()
        await removal
        self.assertIsNone(manager.data["session"])
        self.assertNotIn("one", manager.data["entries"])
        issue = self.issues[("better_heating", "learning_recovery:one")]
        self.assertTrue(issue["is_persistent"])
        self.assertIn("switch.paused (previously off)", issue["translation_placeholders"]["switches"])

    async def test_removal_serializes_with_new_manager_setup(self):
        import asyncio

        model = {"name": "House", "generators": [], "circuits": [], "zones": []}
        first, second = self.entry("one", model), self.entry("two", model)
        self.entries = [first]
        await self.integration.async_setup_entry(self.hass, first)
        manager = self.hass.data["better_heating"]["calibration"]
        manager.data["session"] = {"entry_id": "one", "phase": "preparation", "learning_switches": []}
        await manager.store.async_save(manager.data)
        await self.integration.async_unload_entry(self.hass, first)
        self.entries = [second]
        entered, release = asyncio.Event(), asyncio.Event()

        async def restore(_session):
            entered.set()
            await release.wait()

        with patch.object(manager, "_restore_learning", side_effect=restore):
            removal = asyncio.create_task(self.integration.async_remove_entry(self.hass, first))
            await entered.wait()
            setup = asyncio.create_task(self.integration.async_setup_entry(self.hass, second))
            await asyncio.sleep(0)
            self.assertFalse(setup.done())
            release.set()
            await asyncio.gather(removal, setup)
        new_manager = self.hass.data["better_heating"]["calibration"]
        self.assertIsNot(new_manager, manager)
        self.assertIsNone(new_manager.data["session"])

    async def test_learning_pause_is_restored_and_user_changes_are_not_overwritten(self):
        from datetime import datetime, timedelta, timezone

        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}],
        }
        entry = self.entry("one", model)
        bt = SimpleNamespace(
            domain="better_thermostat", entry_id="bt", title="Thermostat",
            data={"temperature_sensor": "sensor.room"}, options={},
        )
        self.entries = [entry, bt]
        self.areas = [SimpleNamespace(id="room", name="Room", temperature_entity_id="sensor.room")]
        self.entities = {
            "sensor.room": SimpleNamespace(
                entity_id="sensor.room", platform="mqtt", domain="sensor", area_id="room",
                device_id=None, name="Room", original_name=None, disabled_by=None,
                unique_id="room", device_class="temperature",
            ),
            "climate.bt": SimpleNamespace(
                entity_id="climate.bt", platform="better_thermostat", domain="climate",
                area_id="room", device_id=None, name="BT", original_name=None, disabled_by=None,
                unique_id="thermostat", config_entry_id="bt", device_class=None,
            ),
            "switch.bt": SimpleNamespace(
                entity_id="switch.bt", platform="better_thermostat", domain="switch",
                area_id="room", device_id=None, name="Pause", original_name=None, disabled_by=None,
                unique_id="thermostat_pause_learning", config_entry_id="bt", device_class=None,
            ),
        }
        initial = datetime(2026, 1, 1, tzinfo=timezone.utc)
        states = {
            "sensor.room": SimpleNamespace(state="20", attributes={
                "unit_of_measurement": "°C", "device_class": "temperature",
            }),
            "switch.bt": SimpleNamespace(state="off", attributes={}, last_changed=initial),
        }
        self.hass.states.get = states.get
        async def service(_domain, action, _data, *, blocking):
            self.assertTrue(blocking)
            states["switch.bt"].state = "on" if action == "turn_on" else "off"
            states["switch.bt"].last_changed += timedelta(seconds=1)
        self.hass.services = SimpleNamespace(async_call=AsyncMock(side_effect=service))
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        await manager.begin_live("one", True)
        self.assertEqual(states["switch.bt"].state, "on")
        restarted = self.integration.CalibrationManager(self.hass, manager.get_model)
        await restarted.load()
        await restarted.cancel("one")
        self.assertEqual(states["switch.bt"].state, "off")
        manager = restarted
        await manager.prepare("one", ["sensor.room"], True)
        self.assertEqual(states["switch.bt"].state, "on")
        await manager.cancel("one")
        self.assertEqual(states["switch.bt"].state, "off")
        states["switch.bt"].state = "on"
        await manager.prepare("one", ["sensor.room"], True)
        await manager.cancel("one")
        self.assertEqual(states["switch.bt"].state, "on")
        states["switch.bt"].state = "off"
        await manager.prepare("one", ["sensor.room"], True)
        states["switch.bt"].state = "off"
        states["switch.bt"].last_changed += timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError, "learning switch changed"):
            await manager.start_timer("one", (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        await manager.cancel("one")
        await manager.prepare("one", ["sensor.room"], True)
        await manager.start_timer("one", (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        states["switch.bt"].last_changed += timedelta(seconds=1)
        await manager.capture()
        self.assertIn("changed during the measurement", manager.view("one")["session"]["error"])
        with self.assertRaisesRegex(ValueError, "restore.*manually"):
            await manager.cancel("one")
        self.assertEqual(states["switch.bt"].state, "on")
        self.assertIsNotNone(manager.view("one")["session"])

    async def test_calibration_entities_expose_interval_and_timestamp(self):
        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}],
        }
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="room", name="Room")]
        await self.integration.async_setup_entry(self.hass, entry)
        sensor = importlib.import_module(f"{PACKAGE}.sensor")
        number = importlib.import_module(f"{PACKAGE}.number")
        sensors, numbers = [], []
        await sensor.async_setup_entry(self.hass, entry, lambda items: sensors.extend(items))
        await number.async_setup_entry(self.hass, entry, lambda items: numbers.extend(items))
        self.assertEqual(len(sensors), 2)
        self.assertEqual(len(numbers), 2)
        self.assertEqual(numbers[0].native_value, 365)
        await numbers[0].async_set_native_value(180)
        self.assertEqual(numbers[0].native_value, 180)
        self.assertIsNone(sensors[0].native_value)
        group = self.hass.data["better_heating"]["calibration"].group("one", "z", "room", "temperature")
        group["last"] = "2026-01-01T00:00:00+00:00"
        self.assertEqual(sensors[0].native_value.isoformat(), group["last"])
        model["zones"][0]["area_ids"] = []
        await self.hass.data["better_heating"]["calibration"].sync_groups("one")
        self.assertEqual(self.hass.data["better_heating"]["calibration"].view("one")["groups"], {})

    async def test_expired_timer_after_restart_requires_a_new_measurement(self):
        from datetime import timedelta

        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}],
        }
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="room", name="Room", temperature_entity_id="sensor.room")]
        self.entities["sensor.room"] = SimpleNamespace(
            entity_id="sensor.room", platform="mqtt", domain="sensor", area_id="room",
            device_id=None, name="Room", original_name=None, disabled_by=None,
            unique_id="room", device_class="temperature",
        )
        self.hass.states.get = lambda entity_id: (
            SimpleNamespace(state="20", attributes={"unit_of_measurement": "°C", "device_class": "temperature"})
            if entity_id == "sensor.room" else None
        )
        await self.integration.async_setup_entry(self.hass, entry)
        manager = self.hass.data["better_heating"]["calibration"]
        session_module = importlib.import_module(manager.__class__.__module__)
        await manager.prepare("one", ["sensor.room"])
        await manager.start_timer("one", (session_module.utc_now() + timedelta(hours=1)).isoformat())
        manager.data["session"]["end"] = (session_module.utc_now() - timedelta(minutes=1)).isoformat()
        restarted = self.integration.CalibrationManager(self.hass, lambda entry_id: model)
        await restarted.load()
        self.assertEqual(restarted.view("one")["session"]["phase"], "legacy")
        self.assertEqual(restarted.view("one")["session"]["readings"], [])
        self.assertEqual(restarted.view("one")["groups"], {})

    async def test_health_issues_follow_configuration_and_calibration(self):
        from datetime import datetime, timezone

        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}],
        }
        entry = self.entry("one", model)
        bt = SimpleNamespace(
            domain="better_thermostat", entry_id="bt", title="Thermostat",
            data={"temperature_sensor": "sensor.wrong", "humidity_sensor": "sensor.humidity"}, options={},
        )
        self.entries = [entry, bt]
        self.areas = [SimpleNamespace(
            id="room", name="Room", temperature_entity_id="sensor.temperature",
            humidity_entity_id="sensor.humidity",
        )]
        self.entities["climate.bt"] = SimpleNamespace(
            entity_id="climate.bt", platform="better_thermostat", domain="climate",
            area_id="room", device_id=None, name="BT", original_name=None, disabled_by=None,
            unique_id="bt", config_entry_id="bt", device_class=None,
        )
        await self.integration.async_setup_entry(self.hass, entry)
        health = self.hass.data["better_heating"]["health"]
        warnings = health.warnings["one"]
        self.assertEqual(sum("has not been calibrated" in item["message"] for item in warnings), 2)
        self.assertTrue(any("sensor.wrong" in item["message"] for item in warnings))
        self.assertEqual(len(self.issues), len(warnings))
        self.assertTrue(all(item["learn_more_url"] == "homeassistant://better-heating#system-health" for item in self.issues.values()))
        bt.data["temperature_sensor"] = "sensor.temperature"
        manager = self.hass.data["better_heating"]["calibration"]
        manager.data["entries"]["one"] = {"groups": {
            f"z:room:{kind}": {"last": datetime.now(timezone.utc).isoformat()}
            for kind in ("temperature", "humidity")
        }}
        health.refresh()
        self.assertFalse(any("sensor.wrong" in item["message"] or "has not been calibrated" in item["message"]
                             for item in health.warnings["one"]))
        self.assertEqual(len(self.issues), len(warnings) - 3)
        manager.data["entries"]["one"]["groups"]["z:room:temperature"]["last"] = "2020-01-01T00:00:00+00:00"
        health.refresh()
        self.assertTrue(any("temperature calibration is due" in item["message"] for item in health.warnings["one"]))

    async def test_health_area_fix_requires_a_current_matching_sensor(self):
        model = {
            "name": "House", "generators": [], "circuits": [],
            "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}],
        }
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="room", name="Room", temperature_entity_id=None)]
        self.entities["sensor.room"] = SimpleNamespace(
            entity_id="sensor.room", platform="mqtt", domain="sensor", area_id="room",
            device_id=None, name="Room", original_name=None, disabled_by=None,
            unique_id="room", device_class="temperature",
        )
        self.hass.states.get = lambda entity_id: (
            SimpleNamespace(state="20", attributes={"device_class": "temperature"})
            if entity_id == "sensor.room" else None
        )
        await self.integration.async_setup_entry(self.hass, entry)
        health = self.hass.data["better_heating"]["health"]
        warning = next(item for item in health.warnings["one"] if item["action"] == "area_sensor")
        issue = self.issues[("better_heating", warning["id"])]
        self.assertTrue(issue["is_fixable"])
        repair_module = importlib.import_module(f"{PACKAGE}.repairs")
        repair = await repair_module.async_create_fix_flow(self.hass, warning["id"], issue["data"])
        repair.hass = self.hass
        form = await repair.async_step_init()
        self.assertEqual(form["step_id"], "init")
        self.assertEqual(form["data_schema"]["entity_id"]["options"][0]["value"], "sensor.room")
        invalid = await repair.async_step_init({"entity_id": "sensor.other"})
        self.assertEqual(invalid["errors"]["base"], "not_available")
        with self.assertRaisesRegex(ValueError, "no longer available"):
            health.apply_area_sensor("one", warning["id"], "sensor.other")
        for state_value in ("unknown", "unavailable"):
            self.hass.states.get = lambda entity_id: SimpleNamespace(
                state=state_value, attributes={"device_class": "temperature"}
            ) if entity_id == "sensor.room" else None
            health.refresh()
            self.assertFalse(any(item["action"] == "area_sensor" for item in health.warnings["one"]))
            with self.assertRaisesRegex(ValueError, "no longer available"):
                health.apply_area_sensor("one", warning["id"], "sensor.room")
        self.hass.states.get = lambda entity_id: SimpleNamespace(
            state="20", attributes={"device_class": "temperature"}
        ) if entity_id == "sensor.room" else None
        self.assertEqual((await repair.async_step_init({"entity_id": "sensor.room"}))["type"], "create_entry")
        self.assertEqual(self.areas[0].temperature_entity_id, "sensor.room")
        self.assertNotIn(warning["id"], {item["id"] for item in health.warnings["one"]})
        with self.assertRaisesRegex(ValueError, "no longer available"):
            health.apply_area_sensor("one", warning["id"], "sensor.room")

    async def test_websocket_admin_can_start_live_and_fix_area_nonadmin_cannot_write(self):
        model = {"name": "House", "generators": [], "circuits": [],
                 "zones": [{"id": "z", "name": "Room", "area_ids": ["room"]}]}
        entry = self.entry("one", model)
        self.entries = [entry]
        self.areas = [SimpleNamespace(id="room", name="Room", temperature_entity_id=None)]
        self.entities["sensor.room"] = SimpleNamespace(
            entity_id="sensor.room", platform="mqtt", domain="sensor", area_id="room",
            device_id=None, name="Room", original_name=None, disabled_by=None,
            unique_id="room", device_class="temperature",
        )
        self.hass.states.get = lambda entity_id: (
            SimpleNamespace(state="20", attributes={"unit_of_measurement": "°C", "device_class": "temperature"})
            if entity_id == "sensor.room" else None
        )
        await self.integration.async_setup_entry(self.hass, entry)
        warning = next(item for item in self.hass.data["better_heating"]["health"].warnings["one"]
                       if item["action"] == "area_sensor")
        connection = SimpleNamespace(user=SimpleNamespace(is_admin=True), send_result=Mock(), send_error=Mock())
        fix = {"id": 1, "entry_id": "one", "issue_id": warning["id"], "entity_id": "sensor.room"}
        await self.integration.websocket_fix_health(self.hass, connection, fix)
        self.assertEqual(self.areas[0].temperature_entity_id, "sensor.room")
        await self.integration.websocket_calibration(self.hass, connection, {
            "id": 2, "entry_id": "one", "action": "begin_live",
        })
        self.assertEqual(connection.send_result.call_args.args[1]["session"]["phase"], "live")
        await self.integration.websocket_calibration(self.hass, connection, {
            "id": 6, "entry_id": "one", "action": "prepare", "entity_ids": ["sensor.room"],
        })
        self.assertIn("Reload the browser", connection.send_error.call_args.args[2])
        await self.integration.websocket_calibration(self.hass, connection, {
            "id": 5, "entry_id": "one", "action": "apply", "entity_id": "sensor.room",
        })
        self.assertIn("Unsupported", connection.send_error.call_args.args[2])
        connection.user.is_admin = False
        unauthorized = sys.modules["homeassistant.exceptions"].Unauthorized
        with self.assertRaises(unauthorized):
            await self.integration.websocket_calibration(self.hass, connection, {
                "id": 3, "entry_id": "one", "action": "cancel",
            })
        with self.assertRaises(unauthorized):
            await self.integration.websocket_fix_health(self.hass, connection, fix)
        await self.integration.websocket_calibration(self.hass, connection, {
            "id": 4, "entry_id": "one", "action": "view",
        })
        self.assertEqual(connection.send_result.call_args.args[1]["session"]["phase"], "live")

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
