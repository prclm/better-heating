const assert = require("node:assert/strict");
const { test } = require("node:test");

class Element {
  constructor() {
    this.children = [];
    this.text = "";
  }
  set textContent(value) {
    this.text = value;
    this.children = [];
  }
  get textContent() {
    return this.text + this.children.map((child) => child.textContent).join("\n");
  }
  append(...children) { this.children.push(...children); }
  addEventListener() {}
}

global.HTMLElement = class extends Element {
  attachShadow() {
    const elements = new Map();
    this.shadowRoot = {
      querySelector(selector) {
        if (!elements.has(selector)) elements.set(selector, new Element());
        return elements.get(selector);
      },
    };
  }
};
global.document = { createElement: () => new Element() };
global.customElements = { define: (_name, component) => { global.Panel = component; } };
require("../custom_components/better_heating/frontend/panel.js");

test("shows live source data, missing links and entry-specific settings link", () => {
  const panel = new global.Panel();
  panel._hass = {
    config: { unit_system: { temperature: "°C" } },
    states: {
      "sensor.outside": { state: "2", attributes: { unit_of_measurement: "°C" } },
      "climate.room": { state: "heat", attributes: {
        current_temperature: 20, temperature: 21, hvac_action: "heating", call_for_heat: true,
      } },
      "sensor.dew": { state: "unavailable", attributes: { unit_of_measurement: "°C" } },
    },
  };
  panel.data = {
    systems: [{ entry_id: "entry1", title: "House", model: {
      name: "House",
      generators: [{ id: "g", name: "Boiler", kind: "central", source: "controller" }],
      circuits: [],
      zones: [{ id: "z", name: "Living", area_ids: [], circuit_ids: [], generator_ids: [],
        device_ids: ["room"], source_entity_ids: [], entities: {
          thermostat: "climate.room", room_temperature: "climate.room", dew_point: "sensor.dew",
        } }],
    } }],
    areas: [], unassigned_sources: [], controllers: [{ id: "controller", name: "BSB" }],
    circuits: [], zone_devices: [{ id: "room", name: "Room thermostat" }],
    entities: [
      { entity_id: "sensor.outside", name: "Outside temperature", device_id: "controller", domain: "sensor" },
      { entity_id: "climate.room", name: "Thermostat", device_id: "room", domain: "climate", platform: "better_thermostat" },
      { entity_id: "sensor.dew", name: "Dew point", device_id: "room", domain: "sensor" },
    ],
  };
  panel.render();
  const content = panel.shadowRoot.querySelector("#content");
  assert.match(content.textContent, /Outside temperature: 2 °C/);
  assert.match(content.textContent, /room temperature: 20 °C/);
  assert.match(content.textContent, /Target temperature: 21 °C/);
  assert.match(content.textContent, /Call for heat: true/);
  assert.match(content.textContent, /dew point: unavailable/);
  assert.match(content.textContent, /No heating circuit linked/);
  assert.ok(content.children.some((element) =>
    element.href === "/config/integrations/integration/better_heating?config_entry=entry1"
  ));
  panel._hass.states["sensor.outside"].state = "3";
  panel._started = true;
  panel.hass = panel._hass;
  assert.match(content.textContent, /Outside temperature: 3 °C/);
});
