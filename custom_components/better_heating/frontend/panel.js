class BetterHeatingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          color: var(--primary-text-color);
          background: var(--primary-background-color);
          min-height: 100%;
        }
        header {
          align-items: center;
          background: var(--app-header-background-color, var(--primary-color));
          color: var(--app-header-text-color, white);
          display: flex;
          height: 56px;
          padding: 0 16px;
        }
        button {
          background: none;
          border: 0;
          color: inherit;
          cursor: pointer;
          font: inherit;
          margin-right: 16px;
          padding: 8px;
        }
        h1 { font-size: 20px; font-weight: 500; margin: 0; }
        main { margin: 24px auto; max-width: 800px; padding: 0 16px; }
        section {
          background: var(--card-background-color);
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px;
        }
        h2 { font-size: 20px; margin-top: 0; }
      </style>
      <header>
        <button type="button" aria-label="Toggle navigation menu">&#9776;</button>
        <h1>Better Heating</h1>
      </header>
      <main>
        <section>
          <h2>Getting started</h2>
          <p>Better Heating is installed. This is an early placeholder.</p>
          <p>Heating monitoring and control are not available yet.</p>
        </section>
      </main>
    `;
    this.shadowRoot.querySelector("button").addEventListener("click", () => {
      this.dispatchEvent(
        new Event("hass-toggle-menu", { bubbles: true, composed: true })
      );
    });
  }
}

customElements.define("better-heating-panel", BetterHeatingPanel);
