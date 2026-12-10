# Better Heating

> **Status: early development.** The integration records heating systems, displays source readings and supports a manual sensor calibration workflow. It does not control heating.

Better Heating is a Home Assistant integration intended to do for the **heat generator** what [Better Thermostat](https://github.com/KartoffelToby/better_thermostat) does for the room: coordinate room demand with the boiler or heat pump, observe its behaviour, and over time help optimise it.

Better Heating brings existing integrations together rather than replacing them: BSB-LAN can provide access to the generator, room thermostats manage rooms, and Home Assistant supplies the home context and existing energy data.

## Why

Smart room thermostats only regulate the room. The heat generator usually follows its own heating curve and knows nothing about them, so rooms and generator can work against each other (see [research notes](docs/research.md)).

## Goals

- Map room thermostats to heating circuits and derive demand per circuit.
- Control the generator through a generic adapter layer. The first target is a gas boiler connected via [BSB-LAN](https://github.com/fredlcore/BSB-LAN).
- Observe, diagnose and learn from the installation's behaviour, and optimise itself within safe limits.
- Use available gas consumption and cost data to analyse heating behaviour and estimate savings against a transparent baseline.
- Add smart features later without changing the core.
- Provide a dashboard strategy and a frontend panel for monitoring and configuration.

## Documents

| Document | Content |
| :--- | :--- |
| [Vision and scope](docs/vision.md) | Goals, non-goals, principles |
| [Requirements](docs/requirements.md) | Functional and non-functional requirements |
| [Architecture](docs/architecture.md) | Layers, adapters, data model, safety |
| [Research](docs/research.md) | Related projects, domain knowledge, sources |
| [Open questions](docs/open-questions.md) | Decisions and research still to do |
| [Roadmap](docs/roadmap.md) | Phased plan |

## Installation

Requires Home Assistant 2026.11 or newer.

[![Open Better Heating in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=prclm&repository=better-heating&category=integration)

1. In **Settings > Marketplace**, select **Add from link** and enter `https://github.com/prclm/better-heating` as an integration.
2. Install Better Heating and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration**, search for **Better Heating**, and complete setup.
4. Open **Better Heating** in the sidebar.

After installation and restart, you can also use this button to start setup:

[![Add Better Heating to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=better_heating)

The setup flow describes one physical system: add generators, heating circuits and heating zones, then review and confirm the configuration. A circuit can be associated with a central generator and a zone can be supplied by multiple circuits and/or directly by decentral generators. A generator can be central, decentral or both. Devices and links can also be left unconfigured.

Available BSB-LAN controllers and circuits are offered as sources; controllers are not assumed to be physical generators. Zone setup identifies why an area is suggested, offers Better Thermostat and Thermal Comfort devices found in selected areas, then lets you choose multiple entities per purpose. For new selections, each area's configured temperature and humidity sensors, all area thermostats and Thermal Comfort dew-point sensors are suggested. Missing area sensors are noted. Climate entities exposing current room temperature or humidity can also be selected manually. Entity area assignments take precedence over device areas. Disabled entities are identified. You confirm all relationships; no heating topology is inferred automatically.

Current outdoor temperature, humidity, pressure and wind speed can be selected from standalone sensors. Weather entities are selected separately and provide a fallback for each measurement when no standalone sensor for it is available. Identifiable BSB-LAN outdoor temperature sensors are suggested. Forecasts and derived estimates are not used. Confirmation creates the config entry and virtual installation, generator, circuit and zone devices. Add another system through **Add integration**; use **Configure** on a Better Heating entry to revise its model. The **Details** tab groups generator, circuit and zone cards, with linked readings grouped by source integration and system-wide outdoor conditions. It polls every five seconds and shows the most recent successful update time. **System Health** shows configuration and calibration warnings, which are also listed in Home Assistant Repairs. Checks that cannot inspect an integration's settings are reported as unverified. Dashboard is a placeholder for a future visualization.

When a Home Assistant area has no temperature or humidity sensor configured, System Health or the corresponding Repair can set one of its assigned sensors after confirmation. Other integrations may also use that area setting. Other source configuration changes must be made in their owning integrations.

## Sensor calibration

Select the temperature and humidity sensors configured in the Home Assistant areas of a heating zone, gather them together and start the timer. They are grouped by heating zone; a sensor shared by zones is selected and measured once. Moving sensors can affect heating control; pausing Better Thermostat learning does not stop heating. The timer and session survive closing the panel or restarting Home Assistant. If Home Assistant is stopped when the timer expires, repeat the measurement rather than using a later reading.

After the timer, compare each category against a manual reference, a selected master sensor or the group mean. A master or mean only gives a relative comparison and can itself be inaccurate; a manual reference is only as accurate as its source. Apply the displayed correction manually, confirm sensors already correct or ignore sensors that cannot be calibrated. Ignored sensors can be included again; choose the reference again after changing the selection. An ignored, unavailable or unconfirmed sensor leaves its area and measurement incomplete.

For Sonoff SNZB-02B, SNZB-02D, SNZB-02DR2, SNZB-02P and SNZB-02WD sensors exposed by Zigbee2MQTT with their standard device and entity identities, the integration can propose an updated calibration offset. The sensor must have reported after the offset last changed; otherwise wait for a fresh report and repeat the measurement. A report's timestamp cannot guarantee that the device has applied the offset. Review and confirm the current and proposed offsets before writing. The device may need waking (press the top button on the SNZB-02B); the write is counted only after its number entity reports the new value. If the offset changes after measurement or no confirmation arrives, check the device and repeat the measurement. Other devices require manual calibration; identical entity names do not guarantee additive offset semantics.

Each zone has a read-only last calibration timestamp and an adjustable interval, initially 365 days, for each linked area and measurement. Optionally pause learning on associated Better Thermostat thermostats during preparation. The integration restores their previous switch states on completion or cancellation when safe; if the switch changed or cannot be verified, restore it manually and retry. If the system is removed before restoration succeeds, a persistent Repair identifies switches needing manual review. A cancelled session does not update calibration timestamps.

The local model stores structure, source references and calibration state. It does not analyse heating demand or control heating. See the [installation model](docs/architecture.md#status-and-installation-model) for implemented and planned scope.

Alternatively, copy `custom_components/better_heating` into your Home Assistant configuration's `custom_components` directory and restart Home Assistant.
