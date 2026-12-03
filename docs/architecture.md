# Architecture (draft)

## Overview

```
Room sources            Core                         Generator adapters
(HA climate, BT)  -->   Installation model   -->     Generic entity adapter
Weather / sensors       Demand aggregation           BSB-LAN adapter
Diagnostics sources     Cycle detection              (future adapters)
Energy / cost data      Consumption analysis
HA areas / context      Baselines / estimates
                        Learning / suggestions
                        Strategy modules
                        Safety layer

                  Frontend: dashboard strategy + sidebar panel
```

## Layers

1. **Sources** - read-only inputs: room `climate` entities, optional Better Thermostat attributes and sensors, outdoor temperature, weather forecast, optional diagnostics sources (e.g. Thermal Comfort), energy and cost sources, and Home Assistant's available spatial context.
2. **Installation model** - generators, circuits, rooms, mappings and their properties.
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
- **BSB-LAN adapter:** ships presets and proposes mappings from detected entities or parameters. Detection only suggests; the user confirms.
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
