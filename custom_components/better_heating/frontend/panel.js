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
        .header-status { align-items: center; display: flex; font-size: 12px;
          gap: 8px; margin-left: auto; opacity: 0.9; }
        .spinner { animation: spin 0.8s linear infinite; border: 2px solid currentColor;
          border-right-color: transparent; border-radius: 50%; display: none;
          height: 12px; width: 12px; }
        .spinner.active { display: inline-block; }
        @keyframes spin { to { transform: rotate(360deg); } }
        main { margin: 24px auto; max-width: 1000px; padding: 0 16px; }
        nav { display: flex; gap: 4px; overflow-x: auto; border-bottom: 1px solid var(--divider-color); }
        nav button { background: none; border: 0; border-bottom: 3px solid transparent;
          color: var(--secondary-text-color); cursor: pointer; font: inherit;
          padding: 12px 16px; white-space: nowrap; }
        nav button[aria-selected="true"] { border-bottom-color: var(--primary-color);
          color: var(--primary-text-color); }
        section[hidden] { display: none; }
        .dashboard { padding: 8px 0; }
        .system-card, .node-card {
          background: var(--card-background-color);
          border: 1px solid var(--divider-color);
          border-radius: var(--ha-card-border-radius, 12px);
          margin: 16px 0;
          padding: 20px;
        }
        .system-card { box-shadow: var(--ha-card-box-shadow, none); }
        .system-header { align-items: baseline; display: flex; flex-wrap: wrap;
          gap: 12px; justify-content: space-between; margin-bottom: 12px; }
        h2, h3, h4 { margin: 0; }
        h3 { font-size: 18px; }
        h4 { font-size: 15px; font-weight: 500; margin-bottom: 8px; }
        .node-grid { display: grid; gap: 16px;
          grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); }
        .node-card { margin: 0; padding: 16px; }
        .source-card { background: var(--secondary-background-color);
          border-radius: 8px; margin-top: 12px; padding: 12px; }
        .reading-row, .node-detail { border-bottom: 1px solid var(--divider-color);
          margin: 0; padding: 7px 0; overflow-wrap: anywhere; }
        .reading-row:last-child, .node-detail:last-child { border-bottom: 0; }
        .missing { color: var(--warning-color, var(--secondary-text-color)); }
        .hint { color: var(--secondary-text-color); }
        .error { color: var(--error-color); }
        .edit-link { font-size: 14px; }
        .cal-controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 12px 0; }
        .cal-controls input, .cal-controls select, .cal-controls button { font: inherit; padding: 6px; }
        .cal-row { border-bottom: 1px solid var(--divider-color); display: block; padding: 10px 0; }
      </style>
      <header>
        <button type="button" aria-label="Toggle navigation menu">&#9776;</button>
        <h1>Better Heating</h1>
        <div class="header-status" role="status" aria-live="polite">
          <span id="spinner" class="spinner" aria-hidden="true"></span>
          <span id="updated">Waiting for first update</span>
        </div>
      </header>
      <main>
        <nav role="tablist" aria-label="Better Heating">
          <button type="button" role="tab" id="tab-dashboard" aria-controls="panel-dashboard" aria-selected="true">Dashboard</button>
          <button type="button" role="tab" id="tab-details" aria-controls="panel-details" aria-selected="false" tabindex="-1">Details</button>
          <button type="button" role="tab" id="tab-health" aria-controls="panel-health" aria-selected="false" tabindex="-1">System Health</button>
          <button type="button" role="tab" id="tab-calibration" aria-controls="panel-calibration" aria-selected="false" tabindex="-1">Calibration</button>
          <button type="button" role="tab" id="tab-settings" aria-controls="panel-settings" aria-selected="false" tabindex="-1">Settings</button>
        </nav>
        <section id="panel-dashboard" role="tabpanel" aria-labelledby="tab-dashboard">
          <h2>Dashboard</h2>
          <p class="hint">A visualization of your heating system will be available here in a future release.</p>
        </section>
        <section id="panel-details" class="dashboard" role="tabpanel" aria-labelledby="tab-details" hidden>
          <div class="system-header">
            <h2>Heating systems</h2>
            <p>To add or edit a system, open
              <a href="/config/integrations/integration/better_heating">integration settings</a>.
              Use Configure to edit a system.</p>
          </div>
          <div id="content" aria-live="polite">Loading systems...</div>
          <p class="hint">Only the confirmed structure is recorded. Heating analysis
            and control are not available.</p>
        </section>
        <section id="panel-health" role="tabpanel" aria-labelledby="tab-health" hidden>
          <h2>System Health</h2>
          <p id="health-error" class="error" role="alert"></p>
          <div id="health-content" aria-live="polite">Loading system health...</div>
        </section>
        <section id="panel-calibration" role="tabpanel" aria-labelledby="tab-calibration" hidden>
          <h2>Calibration</h2>
          <p>Gather the participating temperature and humidity sensors together, ideally in a box.
            Moving sensors can affect heating control; pausing learning does not stop heating.</p>
          <div class="cal-controls"><label>Heating system <select id="cal-system"></select></label>
            <button type="button" id="cal-refresh">Refresh</button></div>
          <p id="cal-error" class="error" role="alert"></p>
          <p id="cal-status" role="status"></p>
          <div id="cal-content" aria-live="polite"></div>
        </section>
        <section id="panel-settings" role="tabpanel" aria-labelledby="tab-settings" hidden>
          <h2>Settings</h2>
          <p>Configure systems in <a href="/config/integrations/integration/better_heating">integration settings</a>.</p>
        </section>
      </main>
    `;
    this.shadowRoot.querySelector("header button").addEventListener("click", () => {
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    });
    this._tabs = ["dashboard", "details", "health", "calibration", "settings"];
    this._healthSelections = new Map();
    this._activeTab = "dashboard";
    this._handleHash = () => {
      if (typeof window !== "undefined" && window.location.hash === "#system-health") {
        this.selectTab("health");
      }
    };
    this.shadowRoot.querySelector("#cal-system").addEventListener("change", (event) => {
      this._calEntry = event.target.value;
      this.refreshCalibration();
    });
    this.shadowRoot.querySelector("#cal-refresh").addEventListener("click", () => this.refreshCalibration());
    for (const name of this._tabs) {
      const tab = this.shadowRoot.querySelector(`#tab-${name}`);
      tab.addEventListener("click", () => this.selectTab(name));
      tab.addEventListener("keydown", (event) => {
        const index = this._tabs.indexOf(name);
        const next = event.key === "ArrowRight" ? (index + 1) % this._tabs.length
          : event.key === "ArrowLeft" ? (index + this._tabs.length - 1) % this._tabs.length
          : event.key === "Home" ? 0 : event.key === "End" ? this._tabs.length - 1 : -1;
        if (next < 0) return;
        event.preventDefault();
        this.selectTab(this._tabs[next]);
        this.shadowRoot.querySelector(`#tab-${this._tabs[next]}`).focus();
      });
    }
  }

  selectTab(name) {
    if (!this._tabs.includes(name)) return;
    this._activeTab = name;
    for (const tabName of this._tabs) {
      const selected = name === tabName;
      const tab = this.shadowRoot.querySelector(`#tab-${tabName}`);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      this.shadowRoot.querySelector(`#panel-${tabName}`).hidden = !selected;
    }
    if (name === "calibration") this.calibrationSystems();
  }

  calibrationSystems() {
    if (!this.data) return;
    const systems = this.data.systems.filter((system) => system.model);
    const select = this.shadowRoot.querySelector("#cal-system");
    select.textContent = "";
    if (!systems.some((system) => system.entry_id === this._calEntry)) {
      this._calEntry = systems[0]?.entry_id;
    }
    for (const system of systems) {
      const option = document.createElement("option");
      option.value = system.entry_id;
      option.textContent = system.model.name || system.title;
      select.append(option);
    }
    if (!this._calEntry) {
      this.shadowRoot.querySelector("#cal-content").textContent = "No heating systems configured.";
      return;
    }
    select.value = this._calEntry;
    this.refreshCalibration();
  }

  async refreshCalibration() {
    if (!this._calEntry || !this._hass || this._calBusy) return;
    await this.calibrationAction("view");
  }

  async calibrationAction(action, values = {}) {
    if (this._calBusy) return;
    this._calBusy = true;
    const error = this.shadowRoot.querySelector("#cal-error");
    error.textContent = "";
    const status = this.shadowRoot.querySelector("#cal-status");
    status.textContent = "";
    const entryId = this._calEntry;
    try {
      const state = await this._hass.callWS({
        type: "better_heating/calibration", entry_id: entryId, action, ...values,
      });
      if (entryId !== this._calEntry) return;
      this._calibration = state;
      const editing = this.shadowRoot.activeElement?.matches("input[type=number], select");
      if (action !== "view" || !editing) this.renderCalibration(state);
      if (action === "finish" || action === "finish_live") {
        const system = this.data?.systems.find((item) => item.entry_id === entryId);
        const names = new Map((system?.model?.zones || []).map((item) => [item.id, item.name]));
        const areas = new Map((this.data?.areas || []).map((item) => [item.id, item.name]));
        status.textContent = state.incomplete.length
          ? `Finished. Incomplete: ${state.incomplete.map((item) =>
            `${names.get(item.zone_id) || item.zone_id} / ${areas.get(item.area_id) || item.area_id} / ${item.category}`).join("; ")}.`
          : "Calibration finished.";
      }
    } catch (err) {
      if (entryId === this._calEntry) {
        error.textContent = `Calibration: ${err.message || err}${["prepare", "begin_live", "add_live"].includes(action)
          ? " Refresh to review or cancel a partially started session."
          : ""}`;
      }
    } finally {
      this._calBusy = false;
      if (entryId !== this._calEntry) this.refreshCalibration();
    }
  }

  renderCalibration(state) {
    if (!state.session || state.session.phase === "live" || state.busy) {
      this.renderLiveCalibration(state);
      return;
    }
    const root = this.shadowRoot.querySelector("#cal-content");
    root.textContent = "";
    const message = document.createElement("p");
    message.textContent = "An earlier or partially started calibration session must be cancelled before starting live calibration. Learning will be restored where safe.";
    root.append(message);
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Cancel previous session";
    cancel.addEventListener("click", () => this.calibrationAction("cancel"));
    root.append(cancel);
  }

  renderLiveCalibration(state) {
    const root = this.shadowRoot.querySelector("#cal-content");
    root.textContent = "";
    const element = (parent, tag, text = "", className = "") => {
      const child = document.createElement(tag);
      child.textContent = text;
      child.className = className;
      parent.append(child);
      return child;
    };
    const button = (parent, text, callback) => {
      const item = element(parent, "button", text);
      item.type = "button";
      item.addEventListener("click", callback);
      return item;
    };
    if (state.busy) {
      element(root, "p", "Another heating system has an active calibration session.");
      return;
    }
    const session = state.session;
    const toggleLabel = element(root, "label", "", "cal-row");
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.setAttribute("role", "switch");
    toggle.checked = Boolean(session);
    toggleLabel.append(toggle);
    element(toggleLabel, "span", " Live calibration");
    const pauseLabel = element(root, "label", "", "cal-row");
    const pause = document.createElement("input");
    pause.type = "checkbox";
    pause.checked = session ? session.pause_learning : Boolean(this._pauseLearning);
    pause.disabled = Boolean(session);
    pause.addEventListener("change", () => { this._pauseLearning = pause.checked; });
    pauseLabel.append(pause);
    element(pauseLabel, "span", " Pause learning for associated Better Thermostat thermostats");
    toggle.addEventListener("change", () => {
      if (toggle.checked) {
        this._calDrafts = {};
        this.calibrationAction("begin_live", { pause_learning: pause.checked });
      } else if (window.confirm("Save confirmed sensors and finish calibration?")) {
        this.calibrationAction("finish_live");
      } else if (window.confirm("Cancel calibration without saving?")) {
        this.calibrationAction("cancel");
      } else {
        toggle.checked = true;
      }
    });
    if (!session) {
      element(root, "p", "The temperature and humidity sensors configured in heating-zone areas are included automatically.");
      return;
    }
    element(root, "p", "Adjust each device manually and wait for its readings to stabilize. A master or mean is a relative comparison and may be inaccurate; a manual reference is only as accurate as its source.", "hint");
    if (session.learning_switches.some((item) => item.status === "pending")) {
      element(root, "p", "Learning could not be paused completely. Cancel and restore learning before retrying.", "error");
    }
    if (session.learning_changed) element(root, "p", "A learning switch changed during calibration; review its state.", "error");
    const system = this.data?.systems.find((item) => item.entry_id === this._calEntry);
    const zones = new Map((system?.model?.zones || []).map((item) => [item.id, item.name]));
    const areas = new Map((this.data?.areas || []).map((item) => [item.id, item.name]));
    const canonicalDifference = (result) => result.unit === "°F" ? result.difference * 5 / 9 : result.difference;
    for (const category of ["temperature", "humidity"]) {
      element(root, "h3", category === "temperature" ? "Temperature" : "Humidity");
      const readings = session.readings.filter((item) => item.category === category);
      const ref = session.references[category] || {};
      if (ref.method === "mean" && ref.reference != null) {
        element(root, "p", `Group mean snapshot: ${Number(ref.reference.toFixed(2))} ${ref.unit}. Set the reference again to recalculate.`, "hint");
      }
      this._calDrafts ||= {};
      const draft = this._calDrafts[category] ||= {
        method: ref.method || "manual", reference: ref.reference ?? "", unit: ref.unit || (category === "temperature" ? "°C" : "%"),
        master: ref.master || "", tolerance: session.tolerances[category],
      };
      const controls = element(root, "div", "", "cal-controls");
      const select = (label, values, field) => {
        const input = document.createElement("select");
        input.setAttribute("aria-label", `${category} ${label}`);
        for (const [value, name] of values) {
          const option = element(input, "option", name);
          option.value = value;
        }
        input.value = draft[field];
        input.addEventListener("change", () => { draft[field] = input.value; });
        controls.append(input);
        return input;
      };
      select("reference method", [["manual", "Manual reference"], ["master", "Master sensor"], ["mean", "Group mean"]], "method");
      const reference = document.createElement("input");
      reference.type = "number";
      reference.step = "any";
      reference.value = draft.reference;
      reference.setAttribute("aria-label", `${category} reference value`);
      reference.addEventListener("input", () => { draft.reference = reference.value; });
      controls.append(reference);
      select("reference unit", (category === "temperature" ? ["°C", "°F", "K"] : ["%"]).map((x) => [x, x]), "unit");
      select("master sensor", readings.filter((item) => !item.error).map((item) => [item.entity_id, item.name]), "master");
      const tolerance = document.createElement("input");
      tolerance.type = "number";
      tolerance.min = "0";
      tolerance.step = "any";
      tolerance.value = draft.tolerance;
      tolerance.setAttribute("aria-label", `${category} tolerance (${category === "temperature" ? "°C" : "%"})`);
      tolerance.addEventListener("input", () => { draft.tolerance = tolerance.value; });
      controls.append(tolerance);
      button(controls, "Set reference", () => {
        if (draft.tolerance === "" || (draft.method === "manual" && draft.reference === "")) {
          this.shadowRoot.querySelector("#cal-error").textContent = "Enter a reference value and tolerance.";
          return;
        }
        const values = { category, method: draft.method, unit: draft.unit, tolerance: Number(draft.tolerance) };
        if (draft.method === "manual") values.reference = Number(draft.reference);
        if (draft.method === "master") values.master = draft.master;
        this.calibrationAction("reference_live", values);
      });
      if (session.reference_errors[category]) element(root, "p", session.reference_errors[category], "error");
      const addControls = element(root, "div", "", "cal-controls");
      const add = document.createElement("select");
      add.setAttribute("aria-label", `Add ${category} sensor`);
      for (const item of (state.candidates || []).filter((item) => item.category === category && !item.disabled
        && !readings.some((reading) => reading.entity_id === item.entity_id))) {
        const option = element(add, "option", `${item.name} (${item.entity_id})`);
        option.value = item.entity_id;
      }
      addControls.append(add);
      button(addControls, "Add sensor", () => {
        if (add.value) this.calibrationAction("add_live", { entity_id: add.value, category });
      });
      const results = new Map(session.results.filter((item) => item.category === category).map((item) => [item.entity_id, item]));
      const groups = [
        ["Below reference", []], ["At reference", []], ["Above reference", []], ["Unavailable or no reference", []],
      ];
      for (const reading of readings) {
        const result = results.get(reading.entity_id);
        const difference = result && canonicalDifference(result);
        const index = !result ? 3 : Math.abs(difference) <= session.tolerances[category] + 1e-9 ? 1 : difference > 0 ? 0 : 2;
        groups[index][1].push({ reading, result, difference });
      }
      groups[0][1].sort((a, b) => b.difference - a.difference);
      groups[2][1].sort((a, b) => b.difference - a.difference);
      for (const [heading, rows] of groups) {
        element(root, "h4", heading);
        for (const { reading, result } of rows) {
          const row = element(root, "div", "", "cal-row");
          const label = element(row, "label");
          const check = document.createElement("input");
          check.type = "checkbox";
          check.disabled = !result;
          check.checked = Boolean(session.confirmations[`${category}:${reading.entity_id}`]);
          check.addEventListener("change", () => this.calibrationAction("confirm_live", {
            entity_id: reading.entity_id, category, confirmed: check.checked,
          }));
          label.append(check);
          const format = (number) => Number(number.toFixed(2)).toString();
          const age = reading.last_updated ? `${Math.max(0, Math.floor((Date.now() - new Date(reading.last_updated).getTime()) / 1000))}s ago` : "unknown";
          const locations = (reading.associations || []).map((item) =>
            `${zones.get(item.zone_id) || item.zone_id} / ${areas.get(item.area_id) || item.area_id}`).join(", ");
          element(label, "span", ` ${reading.name} (${reading.entity_id}): ${result
            ? `${format(result.actual)} → ${format(result.difference)} → ${format(result.target)} ${result.unit}`
            : reading.error || "Choose a reference"}${locations ? ` · ${locations}` : ""} · updated ${age}`);
          button(row, "Remove", () => this.calibrationAction("remove_live", { entity_id: reading.entity_id, category }));
        }
      }
    }
    element(root, "p", "Removed, unavailable or unconfirmed area sensors leave their area incomplete. Extra sensors are for comparison only.", "hint");
  }

  connectedCallback() {
    if (typeof window !== "undefined") {
      window.addEventListener("hashchange", this._handleHash);
      this._handleHash();
    }
    if (!this._pollTimer) {
      this._pollTimer = setInterval(() => this.load(), 5000);
    }
    if (this._hass && !this._started) {
      this._started = true;
      this.load();
    }
  }

  disconnectedCallback() {
    if (typeof window !== "undefined") window.removeEventListener("hashchange", this._handleHash);
    clearInterval(this._pollTimer);
    this._pollTimer = undefined;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._started) {
      this._started = true;
      this.load();
    }
  }

  async load() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    this.shadowRoot.querySelector("#spinner").classList.add("active");
    const updated = this.shadowRoot.querySelector("#updated");
    if (!this.data) updated.textContent = "Loading systems...";
    try {
      this.data = await this._hass.callWS({ type: "better_heating/systems" });
      this.render();
      if (this._activeTab === "calibration") {
        if (!this._calEntry) this.calibrationSystems();
        else if (["waiting", "live"].includes(this._calibration?.session?.phase)) this.refreshCalibration();
      }
      this._lastUpdated = new Date();
      updated.textContent = `Updated ${this._lastUpdated.toLocaleString()}`;
    } catch (error) {
      updated.textContent = this._lastUpdated
        ? `Update failed · last successful update ${this._lastUpdated.toLocaleString()}`
        : "Update failed";
      if (!this.data) {
        const content = this.shadowRoot.querySelector("#content");
        content.textContent = "";
        const message = document.createElement("p");
        message.className = "error";
        message.textContent = `Could not load systems: ${error.message || error}`;
        content.append(message);
      }
    } finally {
      this._loading = false;
      this.shadowRoot.querySelector("#spinner").classList.remove("active");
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
      const systemCard = document.createElement("article");
      systemCard.className = "system-card";
      const header = document.createElement("div");
      header.className = "system-header";
      const title = document.createElement("h3");
      title.textContent = system.model?.name || system.title;
      const edit = document.createElement("a");
      edit.className = "edit-link";
      edit.href = `/config/integrations/integration/better_heating?config_entry=${encodeURIComponent(system.entry_id)}`;
      edit.textContent = "Open integration settings";
      header.append(title, edit);
      systemCard.append(header);
      content.append(systemCard);
      const model = system.model;
      if (!model) {
        this.paragraph(systemCard, "Setup is incomplete. Open integration settings and select Configure.", true);
        continue;
      }
      const nodeGrid = document.createElement("div");
      nodeGrid.className = "node-grid";
      systemCard.append(nodeGrid);
      const outdoorCard = this.card(nodeGrid, "Outdoor conditions");
      const outdoorEntities = new Set();
      const outdoorGroups = new Map();
      const outdoor = { temperature: [], humidity: [], pressure: [], wind_speed: [], weather: [] };
      for (const [purpose, value] of Object.entries(model.outdoor || {})) {
        if (!(purpose in outdoor)) continue;
        for (const id of Array.isArray(value) ? value : [value]) {
          if (!id) continue;
          const target = id.startsWith("weather.") ? "weather" : purpose;
          if (!outdoor[target].includes(id)) outdoor[target].push(id);
        }
      }
      for (const [purpose, value] of Object.entries(outdoor)) {
        if (purpose === "weather") continue;
        for (const entityId of Array.isArray(value) ? value : [value]) {
          if (!entityId) continue;
          const entity = entities.get(entityId);
          const platform = entity?.platform || "other";
          if (!outdoorGroups.has(platform)) outdoorGroups.set(platform, []);
          outdoorGroups.get(platform).push({
            entityId, entity, purpose: `outdoor ${purpose}`, key: `outdoor_${purpose}`,
          });
          outdoorEntities.add(entityId);
        }
      }
      for (const [platform, items] of outdoorGroups) {
        const sourceCard = this.card(outdoorCard, this.integrationName(platform), "source-card");
        for (const item of items) {
          this.reading(sourceCard, item.purpose, item.entityId, item.entity, item.key);
        }
      }
      const weatherIds = outdoor.weather;
      for (const purpose of ["temperature", "humidity", "pressure", "wind_speed"]) {
        const usable = outdoor[purpose].some((id) => {
          const value = this._hass.states[id]?.state;
          return value != null && value !== "" && Number.isFinite(Number(value));
        });
        if (usable) continue;
        const weatherId = weatherIds.find((id) => {
          const state = this._hass.states[id];
          const value = state?.attributes?.[purpose];
          return state && !["unknown", "unavailable"].includes(state.state) &&
            value != null && value !== "" && Number.isFinite(Number(value));
        });
        if (weatherId) {
          const sourceCard = this.card(outdoorCard, "Weather fallback", "source-card");
          this.reading(sourceCard, `outdoor ${purpose.replaceAll("_", " ")} (fallback)`,
            weatherId, entities.get(weatherId), `outdoor_${purpose}`);
        }
      }
      if (!outdoorGroups.size && !weatherIds.length) this.paragraph(outdoorCard, "No outdoor entities selected.", true);
      const names = new Map([...model.generators, ...model.circuits].map((item) => [item.id, item.name]));
      const generators = new Map(model.generators.map((item) => [item.id, item]));
      for (const [category, label] of [["generators", "Generator"], ["circuits", "Heating circuit"], ["zones", "Heating zone"]]) {
        if (!model[category].length) {
          const card = this.card(nodeGrid, label);
          this.paragraph(card, "Not configured.", true);
        }
      }
      for (const item of model.generators) {
        const card = this.card(nodeGrid, `Generator · ${item.name}`);
        this.paragraph(card, `Supply type: ${item.kind}`, false, "node-detail");
        if (item.source) {
          this.paragraph(card, `BSB-LAN controller: ${reference(devices, item.source)}`, false, "node-detail");
          this.deviceReadings(card, item.source, data.entities, outdoorEntities);
        } else {
          this.paragraph(card, "No BSB-LAN controller linked.", true);
        }
        if (["central", "both"].includes(item.kind) && !model.circuits.some((circuit) => circuit.generator_id === item.id)) {
          this.paragraph(card, "No heating circuit linked.", true);
        }
        if (["decentral", "both"].includes(item.kind) && !model.zones.some((zone) => zone.generator_ids.includes(item.id))) {
          this.paragraph(card, "No heating zone linked directly.", true);
        }
      }
      for (const item of model.circuits) {
        const card = this.card(nodeGrid, `Heating circuit · ${item.name}`);
        this.paragraph(card, `Generator: ${item.generator_id ? reference(names, item.generator_id) : "not linked"}`, !item.generator_id, "node-detail");
        if (item.source) {
          this.paragraph(card, `BSB-LAN circuit: ${reference(devices, item.source)}`, false, "node-detail");
          this.deviceReadings(card, item.source, data.entities);
        } else {
          this.paragraph(card, "No BSB-LAN circuit linked.", true);
        }
        const generator = generators.get(item.generator_id);
        if (generator && !["central", "both"].includes(generator.kind)) {
          this.paragraph(card, "Linked generator is not configured as central.", true);
        }
        if (!model.zones.some((zone) => zone.circuit_ids.includes(item.id))) {
          this.paragraph(card, "No heating zone linked.", true);
        }
      }
      for (const item of model.zones) {
        const card = this.card(nodeGrid, `Heating zone · ${item.name}`);
        this.paragraph(card, `Areas: ${item.area_ids.map((id) => reference(areas, id)).join(", ") || "none"}`, !item.area_ids.length, "node-detail");
        this.paragraph(card, `Supplied by: ${[...item.circuit_ids, ...item.generator_ids].map((id) => reference(names, id)).join(", ") || "not linked"}`, !item.circuit_ids.length && !item.generator_ids.length, "node-detail");
        for (const id of item.generator_ids) {
          const generator = generators.get(id);
          if (generator && !["decentral", "both"].includes(generator.kind)) {
            this.paragraph(card, `${generator.name} is not configured as decentral.`, true);
          }
        }
        const shown = new Set();
        const grouped = new Map();
        for (const [purpose, value] of Object.entries(item.entities || {})) {
          for (const entityId of Array.isArray(value) ? value : [value]) {
            const entity = entities.get(entityId);
            const platform = entity?.platform || "other";
            if (!grouped.has(platform)) grouped.set(platform, []);
            grouped.get(platform).push({
              entityId, entity, purpose: purpose.replaceAll("_", " "), key: purpose,
            });
            shown.add(entityId);
          }
        }
        for (const [platform, items] of grouped) {
          const sourceCard = this.card(card, this.integrationName(platform), "source-card");
          for (const item of items) {
            this.reading(sourceCard, item.purpose, item.entityId, item.entity, item.key);
          }
        }
        for (const id of item.device_ids || []) {
          const device = data.zone_devices.find((candidate) => candidate.id === id);
          this.deviceReadings(card, id, data.entities, shown, device?.name);
        }
        for (const id of item.source_entity_ids || []) {
          if (!shown.has(id)) this.reading(card, "Previous source", id, entities.get(id));
        }
        if (!item.device_ids?.length && !grouped.size && !item.source_entity_ids?.length) {
          this.paragraph(card, "No devices or entities linked.", true);
        }
      }
    }
    this.renderHealth();
  }

  renderHealth() {
    const root = this.shadowRoot.querySelector("#health-content");
    root.textContent = "";
    if (!this.data.health) {
      this.paragraph(root, "System health checks are unavailable.", true);
      return;
    }
    const warnings = Object.values(this.data.health).flat();
    const activeIds = new Set(warnings.filter((item) => item.action === "area_sensor").map((item) => item.id));
    for (const id of this._healthSelections.keys()) {
      if (!activeIds.has(id)) this._healthSelections.delete(id);
    }
    if (!warnings.length) {
      this.paragraph(root, "No system health warnings or hints.");
      return;
    }
    for (const warning of warnings) {
      const card = document.createElement("article");
      card.className = "source-card";
      this.paragraph(card, warning.message, true);
      if (warning.action === "area_sensor") {
        const select = document.createElement("select");
        select.setAttribute("aria-label", `Sensor for ${warning.fix.area_id} ${warning.fix.category}`);
        for (const candidate of warning.fix.candidates) {
          const option = document.createElement("option");
          option.value = candidate.entity_id;
          option.textContent = `${candidate.name} (${candidate.entity_id})`;
          select.append(option);
        }
        const selected = this._healthSelections.get(warning.id);
        if (warning.fix.candidates.some((candidate) => candidate.entity_id === selected)) select.value = selected;
        else this._healthSelections.delete(warning.id);
        select.addEventListener("change", () => this._healthSelections.set(warning.id, select.value));
        card.append(select);
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Set area sensor";
        button.addEventListener("click", async () => {
          if (!window.confirm(`Set ${select.value} as the ${warning.fix.category} sensor for ${warning.fix.area_id}? Other integrations may use this setting.`)) return;
          const error = this.shadowRoot.querySelector("#health-error");
          error.textContent = "";
          button.disabled = true;
          try {
            this.data.health = await this._hass.callWS({
              type: "better_heating/fix_health", entry_id: warning.entry_id,
              issue_id: warning.id, entity_id: select.value,
            });
            this.renderHealth();
          } catch (err) {
            error.textContent = `Could not update the area: ${err.message || err}`;
          } finally {
            button.disabled = false;
          }
        });
        card.append(button);
      } else if (warning.action === "calibration") {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Open calibration";
        button.addEventListener("click", () => {
          this._calEntry = warning.entry_id;
          this.selectTab("calibration");
        });
        card.append(button);
      } else {
        const link = document.createElement("a");
        link.href = warning.href || "/config/integrations/integration/better_heating";
        link.textContent = "Open integration settings";
        card.append(link);
      }
      root.append(card);
    }
  }

  integrationName(platform) {
    return ({
      bsblan: "BSB-LAN",
      better_thermostat: "Better Thermostat",
      thermal_comfort: "Thermal Comfort",
    })[platform] || (platform ? `Other source · ${platform}` : "Other entities");
  }

  card(parent, heading, className = "node-card") {
    const card = document.createElement("article");
    card.className = className;
    const title = document.createElement("h4");
    title.textContent = heading;
    card.append(title);
    parent.append(card);
    return card;
  }

  deviceReadings(parent, deviceId, entities, shown = new Set(), deviceName) {
    if (!deviceId) return;
    const found = entities.filter((entity) => entity.device_id === deviceId &&
      ["climate", "sensor", "binary_sensor", "number", "switch", "water_heater"].includes(entity.domain));
    const visible = found.filter((entity) => !shown.has(entity.entity_id));
    if (!visible.length) {
      if (!found.length) {
        const sourceCard = this.card(parent, `Linked device · ${deviceName || deviceId}`, "source-card");
        this.paragraph(sourceCard, "No source entities found for this device.", true);
      }
      return;
    }
    const groups = new Map();
    for (const entity of visible) {
      const platform = entity.platform || "other";
      if (!groups.has(platform)) groups.set(platform, []);
      groups.get(platform).push(entity);
    }
    for (const [platform, group] of groups) {
      const title = `${this.integrationName(platform)}${deviceName ? ` · ${deviceName}` : ""}`;
      const sourceCard = this.card(parent, title, "source-card");
      for (const entity of group) {
        this.reading(sourceCard, entity.name, entity.entity_id, entity);
        shown.add(entity.entity_id);
      }
    }
  }

  reading(parent, label, entityId, entity, purpose) {
    const state = this._hass.states[entityId];
    if (!state) {
      this.paragraph(parent, `${label}: ${entity?.disabled ? "disabled" : "unavailable or missing"} (${entityId})`, true, "reading-row");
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
      } else if (purpose === "outdoor_temperature" && entity?.domain === "weather") {
        value = attributes.temperature ?? "unknown";
        unit = attributes.temperature_unit || this._hass.config.unit_system.temperature;
      } else if (purpose === "outdoor_humidity" && entity?.domain === "weather") {
        value = attributes.humidity ?? "unknown";
        unit = "%";
      } else if (purpose === "outdoor_pressure" && entity?.domain === "weather") {
        value = attributes.pressure ?? "unknown";
        unit = attributes.pressure_unit || "";
      } else if (purpose === "outdoor_wind_speed" && entity?.domain === "weather") {
        value = attributes.wind_speed ?? "unknown";
        unit = attributes.wind_speed_unit || "";
      }
    }
    this.paragraph(parent, `${label}: ${value}${unit && value !== "unknown" && value !== "unavailable" ? ` ${unit}` : ""} (${entityId})`, value === "unknown" || value === "unavailable", "reading-row");
    if (entityId.startsWith("climate.") && (!purpose || purpose === "thermostat") && !["unknown", "unavailable"].includes(state.state)) {
      const temperatureUnit = attributes.temperature_unit || this._hass.config.unit_system.temperature;
      for (const [key, name] of [["current_temperature", "Current temperature"], ["temperature", "Target temperature"], ["current_humidity", "Current humidity"], ["hvac_action", "HVAC action"], ["preset_mode", "Preset"]]) {
        if (attributes[key] == null) continue;
        const suffix = key.includes("temperature") ? ` ${temperatureUnit}` : key === "current_humidity" ? " %" : "";
        this.paragraph(parent, `${name}: ${attributes[key]}${suffix}`, false, "reading-row");
      }
      if (entity?.platform === "better_thermostat") {
        for (const [key, name] of [["call_for_heat", "Call for heat"], ["heating_blocked_by", "Heating blocked by"], ["window_open", "Window open"], ["door_open", "Door open"]]) {
          if (attributes[key] != null) this.paragraph(parent, `${name}: ${attributes[key]}`, false, "reading-row");
        }
      }
    }
  }

  paragraph(parent, text, missing = false, className = "") {
    const paragraph = document.createElement("p");
    paragraph.className = `${className}${missing ? " missing" : ""}`.trim();
    paragraph.textContent = text;
    parent.append(paragraph);
  }
}

customElements.define("better-heating-panel", BetterHeatingPanel);
