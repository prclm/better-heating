# Better Heating

> **Status: early onboarding.** The integration records the structure of heating systems but does not yet monitor or control heating.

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

Available BSB-LAN controllers and circuits are offered as sources; controllers are not assumed to be physical generators. Zone setup identifies why an area is suggested, offers Better Thermostat and Thermal Comfort devices found in selected areas, then lets you choose multiple entities per purpose. Searchable entity pickers are limited to selected areas and entity class: climate thermostats, temperature sensors, humidity sensors and Thermal Comfort dew-point sensors. Climate entities exposing current room temperature or humidity can also be selected for those purposes. Suitable entities from linked devices are preselected as suggestions; review or change them. Entity area assignments take precedence over device areas. Disabled entities are identified. You confirm all relationships; no heating topology is inferred automatically.

Current outdoor temperature and humidity can also be selected for the whole system from weather entities or standalone sensors. Identifiable BSB-LAN outdoor temperature sensors are suggested. Forecasts and derived estimates are not used in this onboarding. Confirmation creates the config entry and virtual installation, generator, circuit and zone devices. Add another system through **Add integration**; use **Configure** on a Better Heating entry to revise its model. The dashboard groups generator, circuit and zone cards, with linked readings grouped by source integration and system-wide outdoor conditions. It polls every five seconds and shows the most recent successful update time. Missing sources and relationships are called out. An older scaffold entry can be completed using **Configure**; any area selection saved by the earlier prototype is offered when adding its first zone.

The local model stores structure and source references only. No heating measurements are analysed and no heating controls or heating entities are created. See the [installation model](docs/architecture.md#status-and-installation-model) for implemented and planned scope.

Alternatively, copy `custom_components/better_heating` into your Home Assistant configuration's `custom_components` directory and restart Home Assistant.
