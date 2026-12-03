# Better Heating

> **Status: concept phase.** No code yet. This repository collects the concept, architecture, requirements and research for the project.

Better Heating is a planned Home Assistant integration that does for the **heat generator** what [Better Thermostat](https://github.com/KartoffelToby/better_thermostat) does for the room: it coordinates room demand with the boiler or heat pump, observes its behaviour, and over time helps optimise it.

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

## Language

All project content (documentation, code, comments, issues, commits) is written in English.
