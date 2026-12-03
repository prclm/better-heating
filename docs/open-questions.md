# Open questions

- **Name and domain:** the scaffold uses `better_heating`; is it the final integration domain?
- **Licence:** permissive (MIT) or copyleft (AGPL)? Decide before code is written.
- **Control target:** which BSB-LAN parameter should be written for a circuit (room setpoint, operating mode, heating-curve shift)? Needs investigation on the real installation.
- **Demand signal:** how to combine room demand into a circuit demand (any room, weighted, share of rooms)?
- **Hot water circuit:** model it from the start even though it is not installed yet?
- **Detection of BSB-LAN:** which metadata is available in Home Assistant to propose mappings?
- **Learning scope:** which models are meaningful with the available data (outdoor temperature, flow, demand, runtime)?
- **Gas consumption and costs:** which entities or statistics feed the existing Energy dashboard, in which units and intervals, and do they include non-heating loads? Is historical cost data available?
- **Savings:** which baseline and weather normalisation are appropriate, how much comparable history is needed, and how should uncertainty and comfort changes be presented?
- **Home context:** how can existing areas assist mapping without confusing physical rooms with hydraulic circuits? How should the design adapt if the physical-space proposal is implemented?
- **Ventilation:** which optional window or ventilation signals are useful for diagnosis without conflicting with Better Thermostat or Thermal Comfort?
- **Ventilation evidence:** how reliably can contact events and room temperature trends identify ventilation, given outside temperature, sensor placement, ventilation duration and heating changes?
- **Human interaction:** how should users select ventilation notification targets, timing and suppression, and how should recommendations with unknown room or freshness be presented?
- **Future cooling:** if cooling becomes a project goal later, how should it coordinate with existing room integrations without competing with heating control?
- **Safety limits:** which defaults and which fallback behaviour are acceptable?
- **Frontend technology:** the scaffold uses a plain web component; decide on a framework and build setup when functional UI is added.
- **Testing:** how to capture and replay recorded data from a real installation.
- **Minimum Home Assistant version:** the scaffold targets 2026.11 for the built-in Marketplace; revisit compatibility if older releases need support.
