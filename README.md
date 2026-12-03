# Better Heating

> **Status: early scaffold.** The integration can be installed and added to Home Assistant, but does not yet monitor or control heating.

Better Heating is a Home Assistant integration intended to do for the **heat generator** what [Better Thermostat](https://github.com/KartoffelToby/better_thermostat) does for the room: coordinate room demand with the boiler or heat pump, observe its behaviour, and over time help optimise it.

Better Heating brings existing integrations together rather than replacing them: BSB-LAN can provide access to the generator, room thermostats manage rooms, and Home Assistant supplies the home context and existing energy data.

## Installation

Requires Home Assistant 2026.11 or newer.

[![Open Better Heating in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=prclm&repository=better-heating&category=integration)

1. In **Settings > Marketplace**, select **Add from link** and enter `https://github.com/prclm/better-heating` as an integration.
2. Install Better Heating and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration**, search for **Better Heating**, and complete setup.
4. Open **Better Heating** in the sidebar.

After installation and restart, you can also use this button to start setup:

[![Add Better Heating to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=better_heating)

Setup creates one virtual Better Heating installation in the device registry. The sidebar is a placeholder; no heating data is read and no controls or entities are created. Removing the integration removes the sidebar entry. Only one installation can be configured at this stage.

Alternatively, copy `custom_components/better_heating` into your Home Assistant configuration's `custom_components` directory and restart Home Assistant.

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

## Language

All project content (documentation, code, comments, issues, commits) is written in English.
