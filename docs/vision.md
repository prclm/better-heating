# Vision and scope

## Vision

A Home Assistant integration that treats the heating installation as one system: rooms, heating circuits and the heat generator. It observes, explains and gradually optimises, and the user always stays in control.

The initial focus is heating-system optimisation. A broader view of the home's thermal climate can include optional ventilation advice, helping people make decisions that are difficult to automate. Cooling coordination is a possible future direction, not part of the initial scope.

## Principles

1. **Observe first, act later.** The first versions diagnose and recommend. Active control is opt-in, bounded and reversible.
2. **Do not replace a correctly set up installation.** Hydraulic balancing and a sensible heating curve come first. Room control only fine-tunes; it must not work against the generator.
3. **The generator's own protection stays active.** Frost protection, minimum runtimes and safety logic of the native controller are never bypassed.
4. **Generic core, specific adapters.** The core knows capabilities, not brands.
5. **Hard dependencies are minimal.** Standard Home Assistant `climate` entities are the base. Better Thermostat is an optional, valuable data source.
6. **Local first.** Everything runs inside Home Assistant. Optional online features are off by default.
7. **Explainable.** Every decision and every recommendation shows its reason.
8. **Extensible.** Smart features are modules that can be added later.
9. **Bring existing integrations together.** Reuse their capabilities and Home Assistant's home context; do not duplicate or compete with their responsibilities.
10. **Distinguish measurements from estimates.** Consumption and costs are observations; savings are comparisons against an uncertain baseline.
11. **Include people in the loop.** Make relevant advice visible and optionally notify the user when human action may help, without assuming that advice was followed.

## Non-goals (initially)

- Replacing the generator's controller or acting as a safety device.
- Hydraulic design or heat-load calculation.
- Controlling individual room valves (that stays with room thermostats such as Better Thermostat).
- Replacing Home Assistant's Energy dashboard, energy accounting or existing climate integrations.
- Controlling or optimising air conditioning and cooling systems.
- Cloud services.

## First target installation

A gas boiler connected through BSB-LAN, exposing one `climate` entity per heating circuit, outdoor temperature, time sync, and a domestic hot water entity without an installed water heater. Gas consumption and costs are tracked in the Home Assistant Energy dashboard.
