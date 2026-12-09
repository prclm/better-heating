"""BSB-LAN parameter groups available for onboarding."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ParameterGroup:
    """A selectable group of related BSB-LAN parameters."""

    id: str
    label: str
    component: str
    kind: str
    parameters: tuple[int, ...]
    detect: tuple[int, ...] = ()
    writable: bool = False
    default_enabled: bool = False


def _range(first: int, last: int) -> tuple[int, ...]:
    return tuple(range(first, last + 1))


def _circuit(component, label, status, room, flow, pump, offset):
    settings = tuple(
        parameter + offset
        for parameter in (
            700, 710, 712, 714, 720, 721, 726, 730, 732, 740, 741, 750,
            770, 780, 790, 791,
        )
    )
    return (
        ParameterGroup(
            f"{component}_observe",
            f"{label}: current status and temperatures",
            component,
            "observe",
            (status, *room, *flow, *pump),
            detect=(status,),
        ),
        ParameterGroup(
            f"{component}_analysis",
            f"{label}: heating curve and controller model",
            component,
            "analysis",
            settings,
        ),
        ParameterGroup(
            f"{component}_mode_control",
            f"{label}: operating mode",
            component,
            "control",
            (700 + offset,),
            writable=True,
        ),
        ParameterGroup(
            f"{component}_setpoint_control",
            f"{label}: room setpoints",
            component,
            "control",
            (710 + offset, 712 + offset, 714 + offset),
            writable=True,
        ),
        ParameterGroup(
            f"{component}_curve_control",
            f"{label}: heating curve",
            component,
            "control",
            (720 + offset, 721 + offset),
            writable=True,
        ),
        ParameterGroup(
            f"{component}_flow_limit_control",
            f"{label}: flow temperature limits",
            component,
            "control",
            (740 + offset, 741 + offset),
            writable=True,
        ),
    )


PARAMETER_GROUPS = (
    ParameterGroup(
        "generator_observe",
        "Generator: temperatures, output, pressure and run counters",
        "generator",
        "observe",
        (8005, 8310, 8311, 8314, 8316, 8324, 8325, 8326, 8327, 8336, 8337, 8338),
        detect=(8310,),
    ),
    ParameterGroup(
        "generator_analysis",
        "Generator: cycling and combustion diagnostics",
        "generator",
        "analysis",
        (
            2440, 2444, 2445, *_range(2450, 2456), *_range(2540, 2547),
            2730, 2731, 2732, 6110, 6112,
        ),
    ),
    ParameterGroup(
        "generator_diagnostics",
        "Generator: faults and maintenance",
        "generator",
        "diagnostics",
        (6700, 6803, 6813, 6823, 6833, 6843, 7001, *_range(7040, 7045)),
    ),
    ParameterGroup(
        "generator_control",
        "Generator: enable/disable heat generation",
        "generator",
        "control",
        (2201,),
        writable=True,
    ),
    ParameterGroup(
        "outdoor_observe",
        "Outdoor: measured and damped temperature",
        "outdoor",
        "observe",
        (8700, 8703, 8704),
        detect=(8700,),
    ),
    *_circuit("hk1", "Heating circuit 1", 8000, (8740, 8741, 8742), (8743, 8744), (8750,), 0),
    ParameterGroup(
        "hk1_external_room",
        "Heating circuit 1: external room temperature input",
        "hk1",
        "control",
        (10000,),
        writable=True,
    ),
    *_circuit("hk2", "Heating circuit 2", 8001, (8770, 8771, 8772), (8773, 8774), (), 300),
    ParameterGroup(
        "hk2_external_room",
        "Heating circuit 2: external room temperature input",
        "hk2",
        "control",
        (10001,),
        writable=True,
    ),
    ParameterGroup(
        "dhw_observe",
        "Domestic hot water: status, temperatures and run hours",
        "dhw",
        "observe",
        (8003, 8339, 8830, 8831, 8832, 8836),
        detect=(8830,),
    ),
    ParameterGroup(
        "dhw_analysis",
        "Domestic hot water: schedule and hygiene cycle",
        "dhw",
        "analysis",
        (1612, 1614, 1615, 1620, *_range(1640, 1647), 1660, 1661),
    ),
    ParameterGroup("dhw_mode_control", "Domestic hot water: operating mode", "dhw", "control", (1600,), writable=True),
    ParameterGroup("dhw_setpoint_control", "Domestic hot water: setpoint", "dhw", "control", (1610,), writable=True),
    ParameterGroup("dhw_room_input_control", "Domestic hot water: external temperature input", "dhw", "control", (10002,), writable=True),
    ParameterGroup("dhw_boost_control", "Domestic hot water: boost", "dhw", "control", (10019,), writable=True),
    ParameterGroup(
        "solar_observe",
        "Solar: collector temperature and operating hours",
        "solar",
        "observe",
        (8007, 8510, 8530),
        detect=(8510,),
    ),
    ParameterGroup(
        "buffer_observe",
        "Buffer: flow and storage temperature",
        "buffer",
        "observe",
        (8950, 8980),
        detect=(8980,),
    ),
)

PARAMETER_IDS = frozenset(
    parameter
    for group in PARAMETER_GROUPS
    for parameter in (*group.parameters, *group.detect)
)

# Service, OEM and installation configuration parameters are intentionally omitted.
EXCLUDED_PARAMETERS = frozenset(
    {7130, 7140, 2726, *_range(2710, 2727), *_range(6220, 6330), *_range(9500, 9563)}
)


def detect_components(available_parameters):
    """Infer components from parameter numbers exposed by the controller."""
    available = set(available_parameters)
    return {
        group.component
        for group in PARAMETER_GROUPS
        if group.detect and available.intersection(group.detect)
    }


def groups_for_components(components):
    """Return selectable groups for detected components; none are enabled by default."""
    return [group for group in PARAMETER_GROUPS if group.component in components]
