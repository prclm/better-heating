"""Calibration calculations and participant selection."""

import math
from datetime import datetime, timezone


def eligible_sensors(model, entities, areas):
    """Find sensors explicitly selected in areas of configured heating zones."""
    areas_by_id = {area["id"]: area for area in areas}
    entities_by_id = {entity["entity_id"]: entity for entity in entities}
    participants = {}
    for zone in model.get("zones", []):
        for area_id in zone.get("area_ids", []):
            area = areas_by_id.get(area_id)
            if not area:
                continue
            for category in ("temperature", "humidity"):
                entity_id = area.get(f"{category}_entity_id")
                if not entity_id:
                    continue
                entity = entities_by_id.get(entity_id)
                item = participants.setdefault((entity_id, category), {
                    "entity_id": entity_id,
                    "name": entity["name"] if entity else entity_id,
                    "category": category,
                    "disabled": entity["disabled"] if entity else False,
                    "associations": [],
                })
                association = {"zone_id": zone["id"], "area_id": area_id}
                if association not in item["associations"]:
                    item["associations"].append(association)
    return sorted(participants.values(), key=lambda item: (item["name"].casefold(), item["entity_id"]))


def associations(reading):
    """Read current and previously persisted participant associations."""
    if "associations" in reading:
        return {(item["zone_id"], item["area_id"]) for item in reading["associations"]}
    return {(zone, reading["area_id"]) for zone in reading["zone_ids"]}


def _number(value):
    """Reject missing, non-numeric and non-finite readings."""
    if isinstance(value, bool):
        raise ValueError("A numeric value is required")
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError("A numeric value is required") from err
    if not math.isfinite(number):
        raise ValueError("A finite value is required")
    return number


def _canonical(category, value, unit):
    value = _number(value)
    if category == "humidity":
        if unit != "%" or not 0 <= value <= 100:
            raise ValueError("Humidity must be between 0 and 100 percent")
        return value
    if category != "temperature":
        raise ValueError("Unsupported measurement category")
    if unit == "°C":
        result = value
    elif unit == "°F":
        result = (value - 32) * 5 / 9
    elif unit == "K":
        result = value - 273.15
    else:
        raise ValueError("Unsupported temperature unit")
    if result < -273.15:
        raise ValueError("Temperature cannot be below absolute zero")
    return result


def _from_canonical(category, value, unit):
    if category == "humidity" or unit == "°C":
        return value
    if unit == "°F":
        return value * 9 / 5 + 32
    if unit == "K":
        return value + 273.15
    raise ValueError("Unsupported temperature unit")


def snapshot(participants, states):
    """Capture readings without treating unavailable states as measurements."""
    readings = []
    for participant in participants:
        state = states.get(participant["entity_id"])
        reading = {**participant, "value": None, "unit": None, "error": None}
        updated = getattr(state, "last_updated", None) if state else None
        reading["last_updated"] = updated.isoformat() if updated else None
        if participant["disabled"]:
            reading["error"] = "Sensor is disabled"
        elif state is None or state.state in ("unknown", "unavailable"):
            reading["error"] = "Sensor is unavailable"
        else:
            reading["unit"] = state.attributes.get("unit_of_measurement")
            try:
                _canonical(participant["category"], state.state, reading["unit"])
                reading["value"] = _number(state.state)
            except ValueError as err:
                reading["error"] = str(err)
        readings.append(reading)
    return readings


def compare(readings, category, method, *, reference=None, unit=None, master=None):
    """Calculate target and signed correction in each sensor's own unit."""
    selected = [
        reading for reading in readings
        if reading["category"] == category and not reading.get("error") and reading.get("value") is not None
    ]
    if not selected:
        raise ValueError("No participating sensors have valid readings")
    values = [_canonical(category, reading["value"], reading["unit"]) for reading in selected]
    if method == "manual":
        target = _canonical(category, reference, unit)
    elif method == "master":
        index = next((i for i, reading in enumerate(selected) if reading["entity_id"] == master), None)
        if index is None:
            raise ValueError("Select a participating master sensor")
        target = values[index]
    elif method == "mean":
        if reference is not None:
            target = _canonical(category, reference, unit)
        else:
            if len(values) < 2:
                raise ValueError("At least two sensors are needed for a mean")
            target = sum(values) / len(values)
    else:
        raise ValueError("Unsupported reference method")
    return [
        {
            "entity_id": reading["entity_id"],
            "actual": reading["value"],
            "target": _from_canonical(category, target, reading["unit"]),
            "difference": _from_canonical(category, target, reading["unit"]) - reading["value"],
            "unit": reading["unit"],
        }
        for reading in selected
    ]


def completed_groups(readings, decisions):
    """Return zone/area/category groups where every participating sensor is confirmed."""
    groups = {}
    for reading in readings:
        for zone_id, area_id in associations(reading):
            key = (zone_id, area_id, reading["category"])
            groups.setdefault(key, []).append(reading)
    return [
        key for key, items in groups.items()
        if all(
            not item.get("error") and item.get("value") is not None
            and decisions.get(item["entity_id"]) in ("applied", "manual", "correct")
            for item in items
        )
    ]


def utc_now():
    """Return an aware UTC timestamp."""
    return datetime.now(timezone.utc)
