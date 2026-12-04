const assert = require("node:assert/strict");
const { test } = require("node:test");

class Element {
  constructor() {
    this.children = [];
    this.text = "";
    this.classList = {
      values: new Set(),
      add(value) { this.values.add(value); },
      remove(value) { this.values.delete(value); },
    };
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
global.document = { createElement: (tagName) => Object.assign(new Element(), { tagName }) };
global.customElements = { define: (_name, component) => { global.Panel = component; } };
require("../custom_components/better_heating/frontend/panel.js");

test("shows live source data, missing links and entry-specific settings link", async () => {
  const panel = new global.Panel();
  panel._hass = {
    config: { unit_system: { temperature: "°C" } },
    callWS: async () => panel.data,
    states: {
      "sensor.outside": { state: "2", attributes: { unit_of_measurement: "°C" } },
      "weather.home": { state: "cloudy", attributes: { temperature: 6, humidity: 85 } },
      "climate.room": { state: "heat", attributes: {
        current_temperature: 20, temperature: 21, hvac_action: "heating", call_for_heat: true,
      } },
      "sensor.dew": { state: "unavailable", attributes: { unit_of_measurement: "°C" } },
      "sensor.room": { state: "20", attributes: { unit_of_measurement: "°C", device_class: "temperature" } },
    },
  };
  panel.data = {
    systems: [{ entry_id: "entry1", title: "House", model: {
      name: "House",
      outdoor: { temperature: ["sensor.outside"], humidity: ["weather.home"] },
      generators: [{ id: "g", name: "Boiler", kind: "central", source: "controller" }],
      circuits: [],
      zones: [{ id: "z", name: "Living", area_ids: [], circuit_ids: [], generator_ids: [],
        device_ids: ["room"], source_entity_ids: [], entities: {
          thermostat: ["climate.room"], room_temperature: ["sensor.room"], dew_point: ["sensor.dew"],
        } }],
    } }],
    areas: [], unassigned_sources: [], controllers: [{ id: "controller", name: "BSB" }],
    circuits: [], zone_devices: [{ id: "room", name: "Room thermostat" }],
    entities: [
      { entity_id: "sensor.outside", name: "Outside temperature", device_id: "controller", domain: "sensor" },
      { entity_id: "weather.home", name: "Weather", device_id: null, domain: "weather", platform: "openweathermap" },
      { entity_id: "climate.room", name: "Thermostat", device_id: "room", domain: "climate", platform: "better_thermostat" },
      { entity_id: "sensor.dew", name: "Dew point", device_id: "room", domain: "sensor" },
    ],
  };
  panel.render();
  const content = panel.shadowRoot.querySelector("#content");
  assert.match(content.textContent, /outdoor temperature: 2 °C/);
  assert.match(content.textContent, /outdoor temperature: 2 °C/);
  assert.match(content.textContent, /outdoor humidity: 85 %/);
  assert.match(content.textContent, /room temperature: 20 °C/);
  assert.match(content.textContent, /Target temperature: 21 °C/);
  assert.match(content.textContent, /Call for heat: true/);
  assert.match(content.textContent, /dew point: unavailable/);
  assert.match(content.textContent, /No heating circuit linked/);
  const allElements = (element) => [element, ...element.children.flatMap(allElements)];
  assert.ok(allElements(content).some((element) =>
    element.href === "/config/integrations/integration/better_heating?config_entry=entry1"
  ));
  assert.ok(allElements(content).some((element) => element.className === "system-card"));
  assert.ok(allElements(content).some((element) => element.className === "node-card"));
  assert.ok(allElements(content).some((element) => element.className === "source-card"));
  panel._hass.states["sensor.outside"].state = "3";
  panel._started = true;
  await panel.load();
  assert.match(content.textContent, /outdoor temperature: 3 °C/);
});

test("polls every five seconds and shows spinner and last successful update", async () => {
  const panel = new global.Panel();
  const originalSetInterval = global.setInterval;
  const originalClearInterval = global.clearInterval;
  let interval;
  let cleared;
  global.setInterval = (callback, delay) => {
    interval = { callback, delay };
    return interval;
  };
  global.clearInterval = (timer) => { cleared = timer; };
  let calls = 0;
  let resolveFirst;
  panel._hass = {
    callWS: async () => {
      calls += 1;
      if (calls === 1) {
        return new Promise((resolve) => { resolveFirst = resolve; });
      }
      return { systems: [], areas: [], unassigned_sources: [], controllers: [], circuits: [], zone_devices: [], entities: [] };
    },
    states: {},
  };
  try {
    panel.connectedCallback();
    assert.equal(interval.delay, 5000);
    assert.ok(panel.shadowRoot.querySelector("#spinner").classList.values.has("active"));
    resolveFirst({ systems: [], areas: [], unassigned_sources: [], controllers: [], circuits: [], zone_devices: [], entities: [] });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(calls, 1);
    assert.ok(!panel.shadowRoot.querySelector("#spinner").classList.values.has("active"));
    assert.match(panel.shadowRoot.querySelector("#updated").textContent, /^Updated /);
    interval.callback();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(calls, 2);
    panel.disconnectedCallback();
    assert.equal(cleared, interval);
  } finally {
    global.setInterval = originalSetInterval;
    global.clearInterval = originalClearInterval;
  }
});
