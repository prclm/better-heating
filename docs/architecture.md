# Architecture (draft)

## Overview

```
Room sources            Core                         Generator adapters
(HA climate, BT)  -->   Installation model   -->     Generic entity adapter
Weather / sensors       Demand aggregation           BSB-LAN adapter
Diagnostics sources     Cycle detection              (future adapters)
                        Learning / suggestions
                        Strategy modules
                        Safety layer

                  Frontend: dashboard strategy + sidebar panel
```

## Layers

1. **Sources** - read-only inputs: room `climate` entities, optional Better Thermostat attributes and sensors, outdoor temperature, weather forecast, optional diagnostics sources (e.g. Thermal Comfort).
2. **Installation model** - generators, circuits, rooms, mappings and their properties.
3. **Core** - demand aggregation per circuit, cycle detection, indicator computation, learning.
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
- **Sidebar panel:** monitoring, cycles, review queue, suggestions, settings, what-if playground (later).

## Integration with Home Assistant

- Config flow with entity pickers; YAML as an alternative.
- Diagnostic entity category for derived diagnostics.
- Services for manual actions; events for automations.
- Diagnostics download with redaction.

## Open design topics

See [open-questions.md](open-questions.md).
