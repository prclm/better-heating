# Requirements

Status: draft. IDs are stable so they can be referenced from issues.

## Functional

### Installation model
- **F-1** The user can describe an installation: generator(s), heating circuits, optional buffer/DHW, rooms.
- **F-2** Each circuit has a type (radiators, underfloor, mixed) and optional properties (mixer, own pump).
- **F-3** The generator type (gas, heat pump, other) and its control principle (flow- or return-based) can be configured, because strategies depend on it.

### Rooms and demand
- **F-4** Heating zones can reference areas and room `climate` entities and can be mapped to one or more circuits.
- **F-5** Standard Home Assistant `climate` entities are supported; Better Thermostat is optional and adds richer signals.
- **F-6** Per circuit, aggregated demand is derived from the mapped rooms, with the reasons visible.
- **F-7** Window blocks, degraded sensors and unavailable or stale data are handled explicitly; uncertain demand must not silently be treated as zero.

### Adapters
- **F-8** Adapters expose capabilities (read/write, units, limits, minimum write interval, availability), not brand-specific logic.
- **F-9** A generic adapter can be assembled in the UI from existing entities, attributes and services.
- **F-10** A BSB-LAN adapter provides presets and suggested mappings; detection only proposes, the user confirms.
- **F-11** Further adapters can be added without changing the core.

### Observation and diagnosis
- **F-12** Cycles (burner/heating phases, DHW, setback) are detected and stored with duration and available energy data.
- **F-13** Key indicators are shown where data exists: flow/return spread, return temperature (condensing effect for gas), runtime and cycling, and annual performance factor for heat pumps.
- **F-14** An onboarding check points out typical setup problems (e.g. no hydraulic balancing indicated, heating curve too high).
- **F-15** Detect and warn about the return-temperature paradox for return-controlled generators.

### Learning and optimisation
- **F-16** Learn from history, e.g. heat-up behaviour per circuit and the relation between outdoor temperature and required flow.
- **F-17** Suggestions are shown with a reason and applied only on user confirmation (as in WashData).
- **F-18** Optional bounded automatic mode with limits, a change log and instant fallback to the native controller.

### Smart features (modules, later)
- **F-19** Heating-curve shift by forecast daily maximum.
- **F-20** Buffer/DHW boost at efficient times (mainly heat pumps).
- **F-21** Use of humidity/dew point diagnostics (e.g. Thermal Comfort) as an additional constraint.
- **F-22** Schedules, presence, tariff-aware behaviour.

### UI
- **F-23** Config flow with entity pickers and YAML support.
- **F-24** A dashboard strategy that generates an overview of the system.
- **F-25** A sidebar panel for monitoring, cycles, suggestions and settings.
- **F-26** Diagnostics download with sensitive data redacted.

### Integration and evaluation
- **F-27** Reuse existing integrations and Home Assistant entities as sources rather than replacing their functions. All specific integrations remain optional.
- **F-28** Allow users to select available gas consumption and cost sources, including sources used by the Energy dashboard, without requiring the dashboard itself.
- **F-29** Show consumption and cost trends with units, periods, source and data completeness; do not silently attribute whole-home gas use to heating alone.
- **F-30** When sufficient comparable data exists, estimate energy and cost savings against a stated baseline, showing assumptions, comparison periods, relevant weather and comfort differences, and uncertainty. Otherwise show that an estimate is unavailable.
- **F-31** Use Home Assistant areas and other available home context to help map rooms, while allowing explicit circuit assignments and corrections.
- **F-32** Record ventilation and window-related context as optional diagnostic input, without replacing existing ventilation or window-control integrations.
- **F-33** Optionally show existing ventilation recommendations, for example from Thermal Comfort, on the dashboard with their source, affected room and availability, where known. The user decides whether to act; do not generate recommendations or control ventilation in the initial scope.
- **F-34** Allow users to opt in to notifications about available ventilation recommendations using Home Assistant notification facilities. Avoid repeated notifications for unchanged advice, and allow users to configure or disable them.
- **F-35** Where available, correlate optional window-contact states, including those exposed by Better Thermostat, with ventilation recommendations. An open window is an observation, not proof of effective ventilation.
- **F-36** Explore room temperature drops and outdoor temperature as supporting evidence when contacts are unavailable or incomplete. Label any inferred ventilation as uncertain and show missing, stale or insufficient data explicitly; never assume a recommendation was followed.
- **F-37** Onboarding suggests Home Assistant areas with Better Thermostat or Thermal Comfort entities and identifies the integration found. Users select devices in those areas, then choose optional entities per purpose, with matching entities suggested first and other entities selectable.
- **F-38** Onboarding proposes available BSB-LAN controllers and heating circuits, allows user-confirmed generators, circuits and zones with explicit relationships, and creates a separate config entry and virtual devices for each confirmed system.
- **F-39** A system can contain multiple generators. Central generators supply circuits; decentral generators can supply zones directly. A zone can be supplied by multiple circuits. Device classes and relationships may be left unconfigured, with missing configuration surfaced in the sidebar.
- **F-40** Zone entity selection is searchable and multi-select per purpose. Climate entities exposing `current_temperature` or `current_humidity` can serve those purposes. Area-configured temperature and humidity sensors and matching area thermostats and dew-point sensors are suggested; missing area sensors are noted. The read-only Details tab groups live source values by system, device and integration and refreshes every five seconds with a last-update indicator.
- **F-41** Users can select optional system-wide outdoor temperature, humidity, pressure and wind speed sensors. Separately selected weather entities provide fallback current values when no standalone sensor for a measurement is available; an identifiable BSB-LAN outdoor temperature sensor is suggested. Forecasts and derived estimates are not used in the current onboarding.
- **F-42** Users can compare live area-assigned zone temperature and humidity readings against a manual reference, master or mean, with additional sensors available for comparison. Users manually apply corrections and confirm calibrated sensors; removed, unavailable or unconfirmed area sensors do not mark the area calibrated. A master or mean is not evidence of absolute accuracy.
- **F-43** Zone devices expose the last completed calibration and an adjustable interval per area and measurement. System Health reports missing or overdue calibrations and source configuration discrepancies, and mirrors warnings to Home Assistant Repairs. Unverifiable source configuration is reported explicitly.

Heating-system optimisation remains the priority. Better Thermostat's air-conditioning support may inform future cooling coordination, but cooling control and optimisation are outside the initial scope.

## Non-functional

- **N-1** Local only; no mandatory cloud.
- **N-2** Safe by default: no write without explicit enablement; rate-limited writes; clamp to configured limits.
- **N-3** Robust against `unknown`/`unavailable` states; degrade gracefully.
- **N-4** Transparent: decisions and overrides are logged and visible.
- **N-5** Translatable; English is the source language.
- **N-6** Tested with replayable recorded data.
- **N-7** Licence to be decided before code is written (see open questions).
