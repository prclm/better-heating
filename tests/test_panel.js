const assert = require("node:assert/strict");
const { test } = require("node:test");

class Element {
  constructor() {
    this.children = [];
    this.text = "";
    this.listeners = {};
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
  addEventListener(name, callback) { this.listeners[name] = callback; }
  setAttribute(name, value) { this[name] = value; }
  click() { this.listeners.click?.({ target: this }); }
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
  assert.match(content.textContent, /outdoor humidity \(fallback\): 85 %/);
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

test("switches tabs without discarding system details", () => {
  const panel = new global.Panel();
  panel.selectTab("details");
  assert.equal(panel.shadowRoot.querySelector("#tab-details")["aria-selected"], "true");
  assert.equal(panel.shadowRoot.querySelector("#panel-details").hidden, false);
  assert.equal(panel.shadowRoot.querySelector("#panel-dashboard").hidden, true);
  panel.selectTab("health");
  assert.equal(panel.shadowRoot.querySelector("#panel-details").hidden, true);
  assert.equal(panel.shadowRoot.querySelector("#panel-health").hidden, false);
});

test("uses weather only when no selected standalone sensor is available", () => {
  const panel = new global.Panel();
  panel._hass = {
    config: { unit_system: { temperature: "°C" } },
    states: {
      "sensor.outside": { state: "2", attributes: { unit_of_measurement: "°C" } },
      "weather.home": { state: "cloudy", attributes: {
        temperature: 6, humidity: 80, pressure: 1012, pressure_unit: "hPa",
      } },
    },
  };
  panel.data = {
    systems: [{ entry_id: "one", title: "Home", model: {
      name: "Home", generators: [], circuits: [], zones: [],
      outdoor: { temperature: ["sensor.outside"], humidity: [], pressure: [], weather: ["weather.home"] },
    } }],
    areas: [], unassigned_sources: [], controllers: [], circuits: [], zone_devices: [],
    entities: [{ entity_id: "weather.home", domain: "weather" }],
  };
  panel.render();
  const content = panel.shadowRoot.querySelector("#content");
  assert.doesNotMatch(content.textContent, /outdoor temperature \(fallback\)/);
  assert.match(content.textContent, /outdoor humidity \(fallback\): 80 %/);
  assert.match(content.textContent, /outdoor pressure \(fallback\): 1012 hPa/);
  panel._hass.states["sensor.outside"].state = "unavailable";
  panel.render();
  assert.match(content.textContent, /outdoor temperature \(fallback\): 6 °C/);
  panel.data.systems[0].model.outdoor = { weather: ["weather.home"] };
  panel.render();
  assert.match(content.textContent, /outdoor temperature \(fallback\): 6 °C/);
  panel.data.systems[0].model.outdoor = {
    temperature: ["sensor.outside"], humidity: ["sensor.other"], weather: ["weather.home"],
  };
  panel.data.entities.push(
    { entity_id: "sensor.outside", platform: "one" },
    { entity_id: "sensor.other", platform: "two" },
  );
  panel.render();
  assert.equal((content.textContent.match(/outdoor temperature \(fallback\): 6 °C/g) || []).length, 1);
  panel.data.systems[0].model.outdoor = {};
  panel.render();
  assert.match(content.textContent, /No outdoor entities selected/);
});

test("shows calibration corrections and sends explicit per-sensor decisions", async () => {
  const panel = new global.Panel();
  const calls = [];
  const state = {
    busy: false,
    session: {
      phase: "results", error: "A learning switch changed during the measurement; review its state.", participants: [], end: null,
      readings: [{ entity_id: "sensor.room", category: "temperature", name: "Room",
        value: 21, unit: "°C", error: null }],
      results: [{ entity_id: "sensor.room", actual: 21, difference: -1, target: 20, unit: "°C",
        automatic: { entity_id: "number.offset", current: 1, proposed: 0, unit: "°C", last_updated: "now" } }],
      decisions: {},
    },
  };
  panel._calEntry = "one";
  panel._hass = { callWS: async (message) => { calls.push(message); return state; } };
  panel.renderCalibration(state);
  const root = panel.shadowRoot.querySelector("#cal-content");
  assert.match(root.textContent, /21 → -1 → 20 °C/);
  assert.match(root.textContent, /learning switch changed during the measurement/);
  assert.match(root.textContent, /relative comparison/);
  assert.match(root.textContent, /Calibration offset: 1 → 0 °C/);
  const allElements = (element) => [element, ...element.children.flatMap(allElements)];
  const originalWindow = global.window;
  global.window = { confirm: () => true };
  allElements(root).find((element) => element.textContent === "Apply offset").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[0].action, "apply");
  assert.equal(calls[0].proposal.proposed, 0);
  global.window = originalWindow;
  allElements(root).find((element) => element.textContent === "Applied manually").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[1].action, "decide");
  assert.equal(calls[1].decision, "manual");
  assert.equal(calls[1].entity_id, "sensor.room");
  state.session.results = [];
  state.session.decisions = { "sensor.room": "ignored" };
  panel.renderCalibration(state);
  assert.ok(!allElements(root).some((element) => element.textContent === "Ignore"));
  allElements(root).find((element) => element.textContent === "Include again").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[2].action, "decide");
  assert.equal(calls[2].decision, "include");
  assert.equal(calls[2].entity_id, "sensor.room");
});

test("groups configured area sensors by zone and synchronizes shared selection", async () => {
  const panel = new global.Panel();
  const calls = [];
  panel._calEntry = "one";
  panel.data = {
    systems: [{ entry_id: "one", model: { zones: [{ id: "z1", name: "Living" }, { id: "z2", name: "Office" }] } }],
    areas: [{ id: "a1", name: "Lounge" }, { id: "a2", name: "Study" }],
  };
  panel._hass = { callWS: async (message) => { calls.push(message); return { busy: true }; } };
  panel.renderCalibration({ busy: false, session: null, participants: [
    { entity_id: "sensor.shared", name: "Temperature", category: "temperature", error: "Unsupported temperature unit",
      associations: [{ zone_id: "z1", area_id: "a1" }] },
    { entity_id: "sensor.shared", name: "Humidity", category: "humidity", error: null,
      associations: [{ zone_id: "z1", area_id: "a1" }, { zone_id: "z2", area_id: "a2" }] },
  ] });
  const root = panel.shadowRoot.querySelector("#cal-content");
  const all = (element) => [element, ...element.children.flatMap(all)];
  assert.match(root.textContent, /Living/);
  assert.match(root.textContent, /Office/);
  const checks = all(root).filter((item) => item.tagName === "input" && item.type === "checkbox");
  checks[1].checked = true;
  checks[1].listeners.change({ target: checks[1] });
  assert.equal(checks[0].checked, false);
  assert.equal(checks[2].checked, true);
  all(root).find((item) => item.textContent === "Start preparation").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(calls[0].entity_ids, ["sensor.shared"]);
});

test("renders system health warnings and calibration action", () => {
  const panel = new global.Panel();
  panel.data = { health: { one: [{ entry_id: "one", message: "Calibration is due.", action: "calibration" }] } };
  panel.renderHealth();
  const content = panel.shadowRoot.querySelector("#health-content");
  assert.match(content.textContent, /Calibration is due/);
  assert.match(content.textContent, /Open calibration/);
});

test("confirms and sends an explicitly selected area sensor fix", async () => {
  const panel = new global.Panel();
  const calls = [];
  panel.data = { health: { one: [{
    id: "issue", entry_id: "one", message: "Missing sensor", action: "area_sensor",
    fix: { area_id: "room", category: "temperature", candidates: [
      { entity_id: "sensor.room", name: "Room" }, { entity_id: "sensor.other", name: "Other" },
    ] },
  }] } };
  panel._hass = { callWS: async (message) => { calls.push(message); return { one: [] }; } };
  const originalWindow = global.window;
  let confirmation;
  global.window = { confirm: (message) => { confirmation = message; return true; } };
  try {
    panel.renderHealth();
    const root = panel.shadowRoot.querySelector("#health-content");
    const allElements = (element) => [element, ...element.children.flatMap(allElements)];
    let select = allElements(root).find((element) => element.tagName === "select");
    select.value = "sensor.other";
    select.listeners.change({ target: select });
    panel.renderHealth();
    select = allElements(root).find((element) => element.tagName === "select");
    assert.equal(select.value, "sensor.other");
    allElements(root).find((element) => element.textContent === "Set area sensor").click();
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(calls[0], {
      type: "better_heating/fix_health", entry_id: "one", issue_id: "issue", entity_id: "sensor.other",
    });
    assert.match(confirmation, /sensor.other/);
    assert.match(root.textContent, /No system health warnings/);
  } finally {
    global.window = originalWindow;
  }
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
