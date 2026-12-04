class BetterHeatingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; color: var(--primary-text-color);
          background: var(--primary-background-color); min-height: 100%; }
        header { display: flex; align-items: center; height: 56px; padding: 0 16px;
          background: var(--app-header-background-color, var(--primary-color));
          color: var(--app-header-text-color, white); }
        header button { background: none; border: 0; color: inherit; cursor: pointer;
          font: inherit; margin-right: 16px; padding: 8px; }
        h1 { font-size: 20px; font-weight: 500; margin: 0; }
        main { margin: 24px auto; max-width: 800px; padding: 0 16px; }
        section { background: var(--card-background-color);
          border-radius: var(--ha-card-border-radius, 12px); padding: 16px; }
        h2 { margin-top: 0; } h3 { margin-bottom: 4px; }
        .hint { color: var(--secondary-text-color); } .error { color: var(--error-color); }
      </style>
      <header>
        <button type="button" aria-label="Toggle navigation menu">&#9776;</button>
        <h1>Better Heating</h1>
      </header>
      <main>
        <section>
          <h2>Heating systems</h2>
          <p>To add or edit a system, open
            <a href="/config/integrations/integration/better_heating">integration settings</a>.
            Use Configure to edit a system.</p>
          <button id="refresh" type="button">Refresh systems</button>
          <div id="content" aria-live="polite">Loading systems...</div>
          <p class="hint">Only the confirmed structure is recorded. Heating analysis
            and control are not available.</p>
        </section>
      </main>
    `;
    this.shadowRoot.querySelector("header button").addEventListener("click", () => {
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    });
    this.shadowRoot.querySelector("#refresh").addEventListener("click", () => this.load());
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._started) {
      this._started = true;
      this.load();
    } else if (this.data) {
      this.render();
    }
  }

  async load() {
    const content = this.shadowRoot.querySelector("#content");
    content.textContent = "Loading systems...";
    try {
      this.data = await this._hass.callWS({ type: "better_heating/systems" });
      this.render();
    } catch (error) {
      content.textContent = "";
      const message = document.createElement("p");
      message.className = "error";
      message.textContent = `Could not load systems: ${error.message || error}`;
      const retry = document.createElement("button");
      retry.textContent = "Try again";
      retry.addEventListener("click", () => this.load());
      content.append(message, retry);
    }
  }

  render() {
      const content = this.shadowRoot.querySelector("#content");
      const data = this.data;
      content.textContent = "";
      const areas = new Map(data.areas.map((area) => [area.id, area.name]));
      const sources = new Map(
        [...data.areas.flatMap((area) => area.sources), ...data.unassigned_sources]
          .map((source) => [source.entity_id, `${source.name} (${source.entity_id})${source.disabled ? " — disabled" : ""}`])
      );
      const devices = new Map(
        [...data.controllers, ...data.circuits, ...data.zone_devices].map((device) => [device.id, device.name])
      );
      const entities = new Map(data.entities.map((entity) => [entity.entity_id, entity]));
      const reference = (map, id) => map.get(id) || `${id} (no longer available)`;
      if (!data.systems.length) this.paragraph(content, "No systems configured.");
      for (const system of data.systems) {
        const title = document.createElement("h3");
        title.textContent = system.model?.name || system.title;
        content.append(title);
        const edit = document.createElement("a");
        edit.href = `/config/integrations/integration/better_heating?config_entry=${encodeURIComponent(system.entry_id)}`;
        edit.textContent = "Find this system in integration settings";
        content.append(edit);
        const model = system.model;
        if (!model) {
          this.paragraph(content, "Setup is incomplete. Open integration settings and select Configure.");
          continue;
        }
        const names = new Map([...model.generators, ...model.circuits].map((item) => [item.id, item.name]));
        const generators = new Map(model.generators.map((item) => [item.id, item]));
        for (const [category, label] of [["generators", "generator"], ["circuits", "heating circuit"], ["zones", "heating zone"]]) {
          if (!model[category].length) this.paragraph(content, `Not configured: ${label}.`);
        }
        for (const item of model.generators) {
          this.paragraph(content, `Generator: ${item.name} (${item.kind})${item.source ? ` — ${reference(devices, item.source)}` : " — manually entered"}`);
          this.deviceReadings(content, item.source, data.entities);
          if (["central", "both"].includes(item.kind) && !model.circuits.some((circuit) => circuit.generator_id === item.id)) {
            this.paragraph(content, "No heating circuit linked.");
          }
          if (["decentral", "both"].includes(item.kind) && !model.zones.some((zone) => zone.generator_ids.includes(item.id))) {
            this.paragraph(content, "No heating zone linked directly.");
          }
        }
        for (const item of model.circuits) {
          this.paragraph(content, `Heating circuit: ${item.name} — generator: ${item.generator_id ? reference(names, item.generator_id) : "not linked"}${item.source ? ` — ${reference(devices, item.source)}` : ""}`);
          const generator = generators.get(item.generator_id);
          if (generator && !["central", "both"].includes(generator.kind)) {
            this.paragraph(content, "Linked generator is not configured as central.");
          }
          this.deviceReadings(content, item.source, data.entities);
          if (!model.zones.some((zone) => zone.circuit_ids.includes(item.id))) {
            this.paragraph(content, "No heating zone linked.");
          }
        }
        for (const item of model.zones) {
          this.paragraph(content, `Heating zone: ${item.name} — supplied by: ${[...item.circuit_ids, ...item.generator_ids].map((id) => reference(names, id)).join(", ") || "not linked"}`);
          for (const id of item.generator_ids) {
            const generator = generators.get(id);
            if (generator && !["decentral", "both"].includes(generator.kind)) {
              this.paragraph(content, `${generator.name} is not configured as decentral.`);
            }
          }
          this.paragraph(content, `Areas: ${item.area_ids.map((id) => reference(areas, id)).join(", ") || "none"}; previous sources: ${(item.source_entity_ids || []).map((id) => reference(sources, id)).join(", ") || "none"}`);
          const shown = new Set();
          for (const id of item.device_ids || []) {
            this.paragraph(content, `Device: ${reference(devices, id)}`);
          }
          for (const [purpose, entityId] of Object.entries(item.entities || {})) {
            this.reading(content, purpose.replaceAll("_", " "), entityId, entities.get(entityId), purpose);
            shown.add(entityId);
          }
          for (const id of item.device_ids || []) {
            this.deviceReadings(content, id, data.entities, shown);
          }
          for (const id of item.source_entity_ids || []) {
            if (!shown.has(id)) this.reading(content, "Previous source", id, entities.get(id));
          }
        }
      }
  }

  deviceReadings(parent, deviceId, entities, shown = new Set()) {
    if (!deviceId) return;
    const found = entities.filter((entity) => entity.device_id === deviceId &&
      ["climate", "sensor", "binary_sensor", "number", "switch", "water_heater"].includes(entity.domain));
    if (!found.length) this.paragraph(parent, "No source entities found for this device.");
    for (const entity of found) {
      if (shown.has(entity.entity_id)) continue;
      this.reading(parent, entity.name, entity.entity_id, entity);
      shown.add(entity.entity_id);
    }
  }

  reading(parent, label, entityId, entity, purpose) {
    const state = this._hass.states[entityId];
    if (!state) {
      this.paragraph(parent, `${label}: ${entity?.disabled ? "disabled" : "unavailable or missing"} (${entityId})`);
      return;
    }
    const attributes = state.attributes;
    let value = state.state;
    let unit = attributes.unit_of_measurement || "";
    if (state.state !== "unknown" && state.state !== "unavailable") {
      if (purpose === "room_temperature" && entityId.startsWith("climate.")) {
        value = attributes.current_temperature ?? "unknown";
        unit = attributes.temperature_unit || this._hass.config.unit_system.temperature;
      } else if (purpose === "humidity" && entityId.startsWith("climate.")) {
        value = attributes.current_humidity ?? "unknown";
        unit = "%";
      }
    }
    this.paragraph(parent, `${label}: ${value}${unit && value !== "unknown" && value !== "unavailable" ? ` ${unit}` : ""} (${entityId})`);
    if (entityId.startsWith("climate.") && (!purpose || purpose === "thermostat") && !["unknown", "unavailable"].includes(state.state)) {
      const temperatureUnit = attributes.temperature_unit || this._hass.config.unit_system.temperature;
      for (const [key, name] of [["current_temperature", "Current temperature"], ["temperature", "Target temperature"], ["current_humidity", "Current humidity"], ["hvac_action", "HVAC action"], ["preset_mode", "Preset"]]) {
        if (attributes[key] == null) continue;
        const suffix = key.includes("temperature") ? ` ${temperatureUnit}` : key === "current_humidity" ? " %" : "";
        this.paragraph(parent, `${name}: ${attributes[key]}${suffix}`);
      }
      if (entity?.platform === "better_thermostat") {
        for (const [key, name] of [["call_for_heat", "Call for heat"], ["heating_blocked_by", "Heating blocked by"], ["window_open", "Window open"], ["door_open", "Door open"]]) {
          if (attributes[key] != null) this.paragraph(parent, `${name}: ${attributes[key]}`);
        }
      }
    }
  }

  paragraph(parent, text) {
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    parent.append(paragraph);
  }
}

customElements.define("better-heating-panel", BetterHeatingPanel);
