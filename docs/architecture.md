# Architecture (draft)

## Status and installation model

**Implemented:** a configuration flow and options flow record one physical system per Better Heating config entry. On confirmation, the integration creates virtual installation, generator, circuit and zone devices and stores their relationships in the config entry. The sidebar displays the saved model and flags missing references. Multiple systems can be configured.

The implemented model is:

```text
Better Heating config entry = one physical heating system
|
|-- optional system-wide outdoor temperature and humidity sources
|       `-- weather entities or standalone sensors
|
|-- 0..n Generator devices
|       |-- central: can supply heating circuits
|       `-- decentral: can supply zones directly
|           (a generator may support both connections)
|
|-- 0..n Heating circuit devices
|       `-- can supply heating zones
|
`-- 0..n Heating zone devices
        |-- may be supplied by multiple circuits
        |-- may also be supplied directly by decentral generators
        `-- may refer to multiple Home Assistant areas and source entities
```

Generators, circuits and zones belong directly to their config entry; the supply relationships are separate from device ownership. A zone is a heating grouping, not necessarily a single room: for example, an open-plan zone can span several areas and be supplied by both radiators and underfloor heating on different circuits. Zones are not shared across Better Heating config entries in the initial model.

Devices and links are optional: incomplete or purely decentral systems can be saved. A circuit may be linked to one central generator; zones can be linked to multiple circuits and decentral generators. The sidebar notes missing device classes and unlinked components. **Planned later:** consideration of multiple generators supplying one circuit. Do not infer hydraulic topology from discovery.

```text
Existing Home Assistant sources                 Implemented onboarding

BSB-LAN config entry / controller -------> generator candidate
  `-- detected heating circuit device ---> circuit candidate

Areas -----------------------------------> zone candidates
  `-- Better Thermostat climate entities
  `-- Thermal Comfort entities

User reviews and edits candidates and relationships
  -> confirms the system, including any incomplete configuration
  -> creates config entry and virtual devices
  -> can later revise names, sources and relationships
```

BSB-LAN is an interface/controller, not automatically a physical generator. Detection only proposes candidates; the user confirms the generator and all supply relationships. Missing registry references remain visible and correctable rather than being silently replaced. Discovery does not currently determine whether a registered source is operational. Home Assistant's device hierarchy is not a representation of all many-to-many supply relationships, so those relationships are persisted in Better Heating's own model. Existing integrations remain the owners of their devices and entities.

Onboarding records structure and source references, including optional system-wide outdoor temperature, humidity, pressure and wind speed sensors. It suggests identifiable BSB-LAN outdoor temperature sensors and accepts weather entities as fallbacks. The sidebar displays current Home Assistant states from linked sources, including climate and weather attributes where available. Forecasts and derived estimates are not used; forecast support is a future input to investigate. It does not derive heating demand, analyse history or control heating. Existing scaffold entries can be completed through their options flow; a saved prototype area selection is offered for the first zone.

## Future processing overview

```
Room sources            Core                         Generator adapters
(HA climate, BT)  -->   Installation model   -->     Generic entity adapter
Weather / sensors       Demand aggregation           BSB-LAN adapter
Weather forecast*       Cycle detection              (future adapters)
Diagnostics sources     Cycle detection              (future adapters)
Energy / cost data      Consumption analysis
HA areas / context      Baselines / estimates
                        Learning / suggestions
                        Strategy modules
                        Safety layer

                  Frontend: dashboard strategy + sidebar panel
```
*Forecast inputs are documented for future support, but not currently retrieved.

## Layers

1. **Sources** - read-only inputs: room `climate` entities, optional Better Thermostat attributes and sensors, current outdoor temperature and humidity, optional diagnostics sources (e.g. Thermal Comfort), energy and cost sources, and Home Assistant's available spatial context. Weather forecasts are future inputs only.
2. **Installation model** - generators, circuits, heating zones, mappings and their properties.
3. **Core** - demand aggregation per circuit, cycle detection, indicator computation, consumption analysis, learning.
4. **Strategies** - pluggable modules that turn core state into proposed actions (e.g. circuit setpoint, mode).
5. **Safety layer** - validates every proposed action: limits, rate limiting, overrides, fallback to the native controller.
6. **Adapters** - translate abstract actions into entity writes or service calls and report capabilities.
7. **Frontend** - dashboard strategy and sidebar panel.

## Adapter model

An adapter declares **capabilities**:

| Capability | Examples |
| :--- | :--- |
| Read | flow/return temperature, outdoor temperature, burner state, operating mode, fault state |
| Write | circuit setpoint, operating mode, heating-curve shift, DHW setpoint |
| Metadata | unit, min/max/step, minimum write interval, availability policy |

Adapter kinds:

- **Generic entity adapter:** assembled in the UI from entities, attributes and services (inspired by Thermal Comfort's entity/attribute selection).
- **BSB-LAN adapter:** ships component-level parameter groups and offers detected controllers for selection. Groups are opt-in, none preselected; users choose groups rather than individual parameters. Control groups are separate and have no effect unless explicitly enabled by future control support.
- **Future adapters** for other interfaces.

## Data inputs from rooms

- Required: standard `climate` entity (target, current temperature, `hvac_action`/mode).
- Optional with Better Thermostat: call-for-heat, heating blocked by, window/door state, degraded mode, temperature slope, learned heating power and heat loss (K/min, not watts), PID/MPC diagnostics.
- Every optional signal is capability-checked at runtime; missing or stale data is marked, never assumed.
- A room entity may also support cooling. Do not interpret a cooling action as heating demand; cooling coordination is outside the initial scope.

## Existing integration boundaries

Better Heating coordinates existing capabilities rather than replacing them:

| Source | Responsibility |
| :--- | :--- |
| Home Assistant | Entities, automations, areas and available home context |
| BSB-LAN or another adapter | Access to generator and heating circuit parameters |
| Standard `climate` entities / Better Thermostat | Room control and, optionally, room diagnostics |
| Energy sources used by the Energy dashboard | Gas consumption and cost data for analysis |
| Thermal Comfort / weather integrations | Optional indoor climate, humidity, weather and ventilation context |

These are capabilities, not mandatory dependencies. Energy data may come from selected entities or statistics; the supported interfaces and availability of historical cost data require investigation. Do not assume the dashboard exposes a dedicated API or writes data for us.

Home Assistant areas can help discover and present rooms, but a physical area is not necessarily a heating circuit. Circuit mappings remain explicit and user-correctable. The proposed nested physical-space model is not a dependency; use the supported model available in the user's Home Assistant version.

Onboarding marks areas containing Better Thermostat climate entities or Thermal Comfort entities with the integration names. An entity's area takes precedence over its device's area. Users choose supported devices found in those areas, then separate optional searchable, multi-select entity pickers for climate thermostats, temperature sensors, humidity sensors and Thermal Comfort dew-point sensors. Room-temperature pickers also accept climate entities exposing `current_temperature`; humidity pickers accept climate entities exposing `current_humidity`, including Better Thermostat. Area-configured temperature and humidity sensors and all matching area thermostats and dew-point sensors are suggested, while missing area sensors are noted and existing choices are retained. Earlier source references are retained for review and can be removed. System-wide outdoor temperature, humidity, pressure and wind speed use separate standalone sensor pickers; an identifiable BSB-LAN outdoor temperature sensor is suggested. Weather entities are configured separately as fallback sources.

The sidebar's Details tab renders each system as a card, with generator, heating-circuit and heating-zone cards inside it. Source entities appear in nested cards grouped by their owning integration (BSB-LAN, Better Thermostat, Thermal Comfort, or another integration). Weather values are shown as fallback when no selected standalone sensor for a measurement is available. It polls Home Assistant every five seconds, displays the last successful update time, and surfaces unavailable readings, missing references and unlinked components. Dashboard is a placeholder. System Health reports configuration and overdue calibration checks and synchronizes them to Home Assistant Repairs. Source configurations that cannot be inspected are marked unverified.

Calibration uses a persisted session and a server-side timer. Only temperature and humidity sensors explicitly configured in the Home Assistant areas of configured zones participate. The comparison uses a manual reference, a master or a mean; the latter two are relative rather than absolute measurements. Ignored readings are excluded from comparisons, and ignored or unconfirmed sensors prevent a completed timestamp for their zone-area measurement. Zone devices expose timestamp sensors and configurable day intervals. When explicitly requested, the session pauses the identified Better Thermostat learning switches and records their prior state; restoration refuses to overwrite a state that changed since the pause. A persistent Repair identifies switches needing manual review if the system is removed before restoration succeeds. Confirmed automatic offset writes are restricted to verified Zigbee2MQTT Sonoff SNZB-02B, SNZB-02D, SNZB-02DR2, SNZB-02P and SNZB-02WD identities, with a captured offset baseline, a subsequent sensor report, range and step checks and an updated number state required as acknowledgment. A report's timestamp does not prove that the device applied the offset. An attempted write cannot be repeated without a new measurement; other devices require manual calibration. If Home Assistant is stopped when a timer expires, the measurement must be repeated.

## Consumption and savings

- Read selected consumption and cost sources, retaining units, timestamps and provenance. Handle meter resets, gaps and changing tariffs; never silently convert gas volume to energy or sum duplicate sources.
- Correlate available data with heating cycles, outdoor conditions and room comfort. A gas meter may include cooking or hot water, so whole-home consumption is not automatically generator or room consumption.
- Actual energy and costs are distinct from estimated savings. A savings estimate compares a documented baseline and evaluation period, accounting where feasible for weather, occupancy, setpoints, comfort, changes in use and prices. Show assumptions, data coverage and uncertainty; do not claim causation from a simple before/after comparison.
- With insufficient or incomparable data, show measured trends without a savings figure. Cost savings need cost data or an explicitly configured price; energy savings do not imply cost savings under changing tariffs.

## Learning

- Cycle-based, inspired by WashData: detect cycles, store them, derive suggestions from history.
- Start with observation and indicators; learning produces **suggestions**, not silent changes.
- Models stay simple and explainable at first (relation between outdoor temperature, flow temperature and demand; heat-up times).

## Safety

- Writes are disabled until the user enables them per circuit.
- Values are clamped to configured limits and rate-limited.
- The native controller's protection functions remain active.
- Manual override and a "hand back to native control" switch always exist.
- All changes are logged with the reason.

## Frontend

- **Dashboard strategy:** generates an overview (system, circuits and rooms, history, optimisation, status/safety).
- Include measured consumption and cost trends and, when supported by data, clearly labelled savings estimates and their baseline.
- Optionally display existing ventilation advice, such as a selected Thermal Comfort entity, as actionable information for a person. Identify its source and room where known, and show unavailable or stale states; do not generate advice or operate ventilation.
- **Sidebar panel:** monitoring, cycles, review queue, suggestions, settings, what-if playground (later).

## Human interaction

- The dashboard presents recommendations and their context so the user can decide what to do. Optionally, Home Assistant notifications can surface ventilation advice without requiring automated window control.
- Notifications are opt-in and configurable; avoid repeating unchanged advice. A notification or acknowledgement does not prove that the user acted.
- Optional window contacts, including Better Thermostat's reported window state, can show an observed open/close period. A contact alone does not establish how effective ventilation was or why the window was opened.
- A room temperature drop, considered with outdoor temperature and sensor placement, may provide supporting evidence. Other causes such as heating setbacks or sensor disturbances make it uncertain; label inferences separately from contact observations, and report unavailable or stale inputs. If evidence is insufficient, ventilation remains unknown.
- Thermal Comfort remains the source of its advice. Missing or stale input is reported rather than converted into a recommendation.

## Integration with Home Assistant

- Config flow with entity pickers; YAML as an alternative.
- Diagnostic entity category for derived diagnostics.
- Services for manual actions; events for automations.
- Diagnostics download with redaction.

## Open design topics

See [open-questions.md](open-questions.md).
