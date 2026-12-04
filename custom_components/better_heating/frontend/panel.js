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
    }
  }

  async load() {
    const content = this.shadowRoot.querySelector("#content");
    content.textContent = "Loading systems...";
    try {
      const data = await this._hass.callWS({ type: "better_heating/systems" });
      content.textContent = "";
      const areas = new Map(data.areas.map((area) => [area.id, area.name]));
      const sources = new Map(
        [...data.areas.flatMap((area) => area.sources), ...data.unassigned_sources]
          .map((source) => [source.entity_id, `${source.name} (${source.entity_id})${source.disabled ? " — disabled" : ""}`])
      );
      const devices = new Map(
        [...data.controllers, ...data.circuits].map((device) => [device.id, device.name])
      );
      const reference = (map, id) => map.get(id) || `${id} (no longer available)`;
      if (!data.systems.length) this.paragraph(content, "No systems configured.");
      for (const system of data.systems) {
        const title = document.createElement("h3");
        title.textContent = system.model?.name || system.title;
        content.append(title);
        const model = system.model;
        if (!model) {
          this.paragraph(content, "Setup is incomplete. Open integration settings and select Configure.");
          continue;
        }
        const names = new Map([...model.generators, ...model.circuits].map((item) => [item.id, item.name]));
        for (const item of model.generators) {
          this.paragraph(content, `Generator: ${item.name} (${item.kind})${item.source ? ` — ${reference(devices, item.source)}` : " — manually entered"}`);
        }
        for (const item of model.circuits) {
          this.paragraph(content, `Heating circuit: ${item.name} — generator: ${reference(names, item.generator_id)}${item.source ? ` — ${reference(devices, item.source)}` : ""}`);
        }
        for (const item of model.zones) {
          this.paragraph(content, `Heating zone: ${item.name} — supplied by: ${[...item.circuit_ids, ...item.generator_ids].map((id) => reference(names, id)).join(", ")}`);
          this.paragraph(content, `Areas: ${item.area_ids.map((id) => reference(areas, id)).join(", ") || "none"}; sources: ${item.source_entity_ids.map((id) => reference(sources, id)).join(", ") || "none"}`);
        }
      }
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

  paragraph(parent, text) {
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    parent.append(paragraph);
  }
}

customElements.define("better-heating-panel", BetterHeatingPanel);
