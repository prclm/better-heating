# Research and knowledge

This file is a living collection. Add sources and findings as research continues.

## Related projects

| Project | Relevance | Licence |
| :--- | :--- | :--- |
| [Better Thermostat](https://github.com/KartoffelToby/better_thermostat) | Room-level control and per-room diagnostics. Optional data source. Takes no generator into account. | AGPL-3.0 |
| [BSB-LAN](https://github.com/fredlcore/BSB-LAN) | Interface to heating systems with Siemens controllers (BSB, LPB, PPS). First adapter target. Compatibility depends on the controller model. | CC BY-NC-SA 4.0 |
| [ha_washdata](https://github.com/3dg1luk43/ha_washdata) | Cycle detection, suggestions applied on click, review queue, own sidebar panel, modular structure. Architectural inspiration. | AGPL-3.0 |
| [thermal_comfort](https://github.com/dolezsa/thermal_comfort) | Entity-picker config flow, attribute selection, optional inputs, diagnostic entity category. Possible diagnostics source (dew point, ventilation need). | MIT |

Take concepts, not code, unless the licence has been checked. AGPL code has licence consequences.

## Home Assistant energy and physical-space context

- The first installation already tracks gas consumption and costs in the Energy dashboard. Investigate how to reuse its configured sources and available history or statistics without duplicating accounting or requiring the dashboard.
- Gas consumption may be reported as volume or energy, and a meter may cover more than heating. Check units, reset behaviour, tariff history and allocation before analysing it.
- The open [Open Home Foundation physical-space roadmap proposal](https://github.com/OpenHomeFoundation/roadmap/issues/83) explores structures, nested areas and connections. It is a proposal, not an available API or a committed implementation detail. Continue using existing Home Assistant areas until supported alternatives are verified.
- Thermal Comfort's ventilation advice and Better Thermostat's window handling are possible optional context. Ventilation may change measured heat loss; do not interpret an open window as evidence of poor insulation.
- Investigate using optional window contacts and room temperature trends as evidence of ventilation. Contact state shows a window opening, not effective air exchange; temperature drops have multiple causes and depend on sensor placement, outdoor conditions and duration.

## Better Thermostat: per-room diagnostics

Observed in the source (verify against the current version before relying on them):

- Climate attributes: call for heat, window/door open, heating blocked by, active overrides, degraded mode, unavailable sensors, control mode, heating power and heat loss (K/min), filtered room temperature, errors, batteries.
- Sensors: temperature EMA, temperature slope, heating power, heat loss; algorithm-specific PID and MPC sensors.
- Heating power and heat loss are learned rates in K/min, not measured power in watts.
- Diagnostics download includes a flight recorder; it is meant for debugging, not as a runtime interface.

## Domain knowledge (from simon42 video, "Der Heizungsfehler, den FAST jeder Smart-Home-Nutzer macht")

Source: <https://www.youtube.com/watch?v=DC5MAw6Ny0M>. Presenter states he is not a heating engineer; treat claims as hints to verify.

- A room thermostat only regulates the room. The generator follows its heating curve and often does not see room state.
- Return-controlled generators can react paradoxically: closing valves lowers flow and returns colder water, so the generator heats more.
- Overflow valves and buffer tanks decouple rooms and generator in different ways.
- Series-connected radiators can starve downstream radiators when one is closed.
- Typical mistake: raising the heating curve for the whole house because one room is cold. Rule of thumb quoted: about 2.5 % more energy per degree of higher flow temperature. Hydraulic balancing is the better first step.
- Recommended order: hydraulic balancing, then heating curve, then smart room control only where it makes sense.
- Heating-curve method quoted: open all thermostats, set the curve so the warmest-wanted rooms are just comfortable, repeat in autumn, winter, spring, wait 1-3 days after each change.
- Smart idea: shift the curve by the forecast daily maximum; boost buffer and DHW at the warmest time of day (heat pump; benefit must be tested).
- Mixed systems (radiators and underfloor on one circuit) need separate flow temperatures or valve control.
- Verify success on the generator: annual performance factor (heat pump), compressor run length and cycling, flow/return spread, and for gas a cool return (condensing effect).
- Where the room thermostat setback matters little: well-insulated houses with efficient heating; longer absences are better handled by lowering the whole system. Rarely used rooms benefit most.

## Further research to keep open

- What BSB-LAN exposes to Home Assistant (device/entity metadata, parameters, MQTT discovery) and what can be detected reliably.
- BSB-LAN onboarding has optional parameter groups for the generator, outdoor conditions, HK1/HK2, DHW, solar and buffer. All groups, including analysis and control groups, start deselected; users select groups rather than individual parameters. The selected controller and groups are saved as configuration intent. Home Assistant's BSB-LAN integration remains responsible for creating MQTT-backed entities; matching group selections to actual entities and recording history belongs to the read-only observation MVP. No controller writes are performed by onboarding.
- Existing Home Assistant integrations and blueprints for boiler/heat-pump optimisation.
- Generator control strategies: weather compensation, room-influence, modulation, anti-cycling.
- Learning approaches suited to few data points (simple models first).
- Frontend options: custom panel vs dashboard strategy, build tooling, shared patterns.
- Licensing implications of reusing ideas or code.
- Other heating interfaces (OpenTherm, eBUS, Modbus, vendor clouds) to keep the adapter abstraction honest.
- Home Assistant energy configuration, supported statistics access and cost history, including units, resets, tariffs and shared-meter attribution.
- Baselines for weather-normalised consumption and savings, comfort adjustments, data sufficiency and uncertainty.
- Physical-space proposal progress and compatibility with area and device registry APIs.
- How window and ventilation signals can improve diagnostics without duplicating existing integrations.
