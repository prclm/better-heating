"""Focused lifecycle tests using stand-ins for Home Assistant's APIs."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

COMPONENT = Path(__file__).parents[1] / "custom_components" / "better_heating"
PACKAGE = "_better_heating_test"


class FakeConfigFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def _async_current_entries(self):
        return self.entries

    def async_abort(self, *, reason):
        return {"type": "abort", "reason": reason}

    def async_create_entry(self, *, title, data):
        return {"type": "create_entry", "title": title, "data": data}

    def async_show_form(self, *, step_id):
        return {"type": "form", "step_id": step_id}


class ScaffoldTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.registry = Mock()
        self.register_panel = AsyncMock()
        self.remove_panel = Mock()
        components = types.ModuleType("homeassistant.components")
        components.frontend = SimpleNamespace(async_remove_panel=self.remove_panel)
        components.panel_custom = SimpleNamespace(
            async_register_panel=self.register_panel
        )
        modules = {
            "homeassistant": types.ModuleType("homeassistant"),
            "homeassistant.components": components,
            "homeassistant.components.http": SimpleNamespace(
                StaticPathConfig=lambda *args, **kwargs: (args, kwargs)
            ),
            "homeassistant.config_entries": SimpleNamespace(
                ConfigEntry=object, ConfigFlow=FakeConfigFlow, ConfigFlowResult=dict
            ),
            "homeassistant.core": SimpleNamespace(HomeAssistant=object),
            "homeassistant.helpers": types.ModuleType("homeassistant.helpers"),
            "homeassistant.helpers.device_registry": SimpleNamespace(
                async_get=Mock(return_value=self.registry)
            ),
            "homeassistant.loader": SimpleNamespace(
                async_get_integration=AsyncMock(
                    return_value=SimpleNamespace(version="0.1.0")
                )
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

    @staticmethod
    def clear_component_modules():
        for name in list(sys.modules):
            if name == PACKAGE or name.startswith(f"{PACKAGE}."):
                del sys.modules[name]

    async def test_setup_unload_and_reload(self):
        hass = SimpleNamespace(
            data={}, http=SimpleNamespace(async_register_static_paths=AsyncMock())
        )
        entry = SimpleNamespace(entry_id="installation-id")

        self.assertTrue(await self.integration.async_setup_entry(hass, entry))
        self.registry.async_get_or_create.assert_called_once_with(
            config_entry_id="installation-id",
            identifiers={("better_heating", "installation-id")},
            name="Better Heating",
            manufacturer="Better Heating",
            model="Installation",
        )
        self.assertEqual(
            self.register_panel.await_args.kwargs["module_url"],
            "/better_heating_static/panel.js?v=0.1.0",
        )
        self.assertTrue(await self.integration.async_unload_entry(hass, entry))
        self.remove_panel.assert_called_once_with(
            hass, "better-heating", warn_if_unknown=False
        )
        self.assertTrue(await self.integration.async_setup_entry(hass, entry))
        self.assertEqual(hass.http.async_register_static_paths.await_count, 1)
        self.assertEqual(self.register_panel.await_count, 2)

    async def test_config_flow_creates_only_one_installation(self):
        spec = importlib.util.spec_from_file_location(
            f"{PACKAGE}.config_flow", COMPONENT / "config_flow.py"
        )
        flow_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(flow_module)
        flow = flow_module.BetterHeatingConfigFlow()
        flow.entries = []

        self.assertEqual(await flow.async_step_user(), {"type": "form", "step_id": "user"})
        self.assertEqual(
            await flow.async_step_user({}),
            {"type": "create_entry", "title": "Better Heating", "data": {}},
        )
        flow.entries = [object()]
        self.assertEqual(
            await flow.async_step_user({}),
            {"type": "abort", "reason": "single_instance_allowed"},
        )
