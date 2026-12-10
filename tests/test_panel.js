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

test("offers safe cancellation of a previous session", async () => {
  const panel = new global.Panel();
  const calls = [];
  panel._calEntry = "one";
  panel._hass = { callWS: async (message) => { calls.push(message); return { busy: true }; } };
  panel.renderCalibration({ busy: false, session: { phase: "legacy" } });
  const root = panel.shadowRoot.querySelector("#cal-content");
  assert.match(root.textContent, /previous session/i);
  root.children.find((item) => item.textContent === "Cancel previous session").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[0].action, "cancel");
});

test("starts live calibration and renders sorted sensor rows", async () => {
  const panel = new global.Panel();
  const calls = [];
  panel._calEntry = "one";
  panel._hass = { callWS: async (message) => { calls.push(message); return { busy: true }; } };
  panel.renderCalibration({ busy: false, session: null });
  const root = panel.shadowRoot.querySelector("#cal-content");
  const all = (element) => [element, ...element.children.flatMap(all)];
  const checks = all(root).filter((item) => item.tagName === "input" && item.type === "checkbox");
  checks[1].checked = true;
  checks[1].listeners.change({ target: checks[1] });
  checks[0].checked = true;
  checks[0].listeners.change({ target: checks[0] });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[0].action, "begin_live");
  assert.equal(calls[0].pause_learning, true);
  const readings = [
    ["high", 22, -2], ["low-near", 19, 1], ["low-far", 17, 3], ["equal", 20, 0],
    ["high-near", 21, -1],
  ];
  panel.renderCalibration({ busy: false, candidates: [], session: {
    phase: "live", pause_learning: false, learning_switches: [], reference_errors: {},
    tolerances: { temperature: 0.1, humidity: 1 }, confirmations: {},
    references: { temperature: { method: "manual", reference: 20, unit: "°C" } },
    readings: readings.map(([name, value]) => ({ entity_id: `sensor.${name}`, name, category: "temperature",
      value, unit: "°C", error: null, last_updated: new Date().toISOString() })),
    results: readings.map(([name, actual, difference]) => ({ entity_id: `sensor.${name}`, category: "temperature",
      actual, difference, target: 20, unit: "°C" })),
  } });
  const rows = all(root).filter((item) => item.className === "cal-row" && item.tagName === "div");
  assert.deepEqual(rows.map((item) => item.children[0].children[1].textContent.split(" ")[1]),
    ["low-far", "low-near", "equal", "high-near", "high"]);
  assert.match(rows[0].textContent, /updated \d+s ago/);
  assert.match(panel.shadowRoot.innerHTML, /\.cal-row\s*\{[^}]*display:\s*block/);
});

test("keeps in-progress reference input during live refresh", async () => {
  const panel = new global.Panel();
  panel._calEntry = "one";
  panel._hass = { callWS: async () => ({ busy: true }) };
  const root = panel.shadowRoot.querySelector("#cal-content");
  root.textContent = "Editing reference";
  panel.shadowRoot.activeElement = { matches: () => true };
  await panel.calibrationAction("view");
  assert.equal(root.textContent, "Editing reference");
  panel.shadowRoot.activeElement = null;
  await panel.calibrationAction("view");
  assert.match(root.textContent, /Another heating system/);
});

test("shows the captured group mean and offers recalculation", async () => {
  const panel = new global.Panel();
  const calls = [];
  panel._calEntry = "one";
  panel._hass = { callWS: async (message) => { calls.push(message); return { busy: true }; } };
  panel.renderCalibration({ busy: false, candidates: [], session: {
    phase: "live", pause_learning: false, learning_switches: [], reference_errors: {},
    tolerances: { temperature: 0.1, humidity: 1 }, confirmations: {},
    references: { temperature: { method: "mean", reference: 21.25, unit: "°C" } },
    readings: [], results: [],
  } });
  const root = panel.shadowRoot.querySelector("#cal-content");
  assert.match(root.textContent, /Group mean snapshot: 21.25 °C/);
  const all = (element) => [element, ...element.children.flatMap(all)];
  all(root).find((item) => item.textContent === "Set reference").click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[0].method, "mean");
  assert.equal(calls[0].action, "reference_live");
  assert.equal(calls[0].reference, undefined);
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
