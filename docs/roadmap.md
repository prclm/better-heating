# Roadmap (draft)

0. **Concept and physical-system onboarding** (current): discover BSB-LAN, areas, Better Thermostat and Thermal Comfort; confirm generators, circuits, zones and their relationships; create per-system entries and virtual devices; allow corrections and incomplete configuration. Select searchable, multi-purpose zone entities and system-wide current outdoor temperature/humidity sources, then show their live states in a card-based sidebar, grouped by source integration and polled every five seconds. Forecast retrieval and derived estimates are not included.
1. **Further modelling** (planned): investigate multiple generators supplying one circuit.
2. **Spike and observation MVP** (later): inspect the real BSB-LAN installation and existing gas consumption and cost sources; record data; decide control targets and the licence. Add demand aggregation, consumption and cost trends, indicators and a dashboard overview. Read-only. BSB-LAN onboarding offers the detected controller and optional parameter groups (generator, outdoor, HK1/HK2, DHW, solar, buffer); all groups start deselected. Investigate future weather-forecast retrieval separately from current measured outdoor inputs.
3. **Diagnostics and suggestions:** cycle detection, onboarding check, recommendations with reasons, and savings estimates when comparable data supports them.
4. **Bounded control:** opt-in writes with limits, change log and fallback.
5. **Learning and smart modules:** curve shift by forecast, DHW/buffer boost, humidity constraint, schedules.
6. **Frontend panel and further adapters.**

Optional ventilation advice in the dashboard and opt-in notifications support human decisions alongside the heating overview; their delivery phase remains open. Cooling and air-conditioning coordination are possible future research, not part of the initial heating-focused roadmap.
