# Requirements

Status: draft. IDs are stable so they can be referenced from issues.

## Functional

### Installation model
- **F-1** The user can describe an installation: generator(s), heating circuits, optional buffer/DHW, rooms.
- **F-2** Each circuit has a type (radiators, underfloor, mixed) and optional properties (mixer, own pump).
- **F-3** The generator type (gas, heat pump, other) and its control principle (flow- or return-based) can be configured, because strategies depend on it.

### Rooms and demand
- **F-4** Rooms are `climate` entities and can be mapped to one or more circuits.
- **F-5** Standard Home Assistant `climate` entities are supported; Better Thermostat is optional and adds richer signals.
- **F-6** Per circuit, aggregated demand is derived from the mapped rooms, with the reasons visible.
- **F-7** Rooms that are blocked (open window, degraded sensors) are handled explicitly and not counted as plain demand.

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

## Non-functional

- **N-1** Local only; no mandatory cloud.
- **N-2** Safe by default: no write without explicit enablement; rate-limited writes; clamp to configured limits.
- **N-3** Robust against `unknown`/`unavailable` states; degrade gracefully.
- **N-4** Transparent: decisions and overrides are logged and visible.
- **N-5** Translatable; English is the source language.
- **N-6** Tested with replayable recorded data.
- **N-7** Licence to be decided before code is written (see open questions).
