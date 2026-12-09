"""Tests for calibration participant selection and comparison."""

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "calibration", Path(__file__).parents[1] / "custom_components/better_heating/calibration.py"
)
calibration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(calibration)


class CalibrationTests(unittest.TestCase):
    def test_selects_sensors_only_in_configured_zone_areas(self):
        model = {"zones": [
            {"id": "z1", "area_ids": ["living"]},
            {"id": "z2", "area_ids": ["living", "bedroom"]},
        ]}
        entities = [
            {"entity_id": "sensor.room", "name": "Room", "area_id": "living",
             "domain": "sensor", "device_class": "temperature", "disabled": False},
            {"entity_id": "sensor.other", "name": "Other", "area_id": "garden",
             "domain": "sensor", "device_class": "temperature", "disabled": False},
            {"entity_id": "climate.room", "name": "Thermostat", "area_id": "living",
             "domain": "climate", "device_class": "temperature", "disabled": False},
        ]
        result = calibration.eligible_sensors(model, entities)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["zone_ids"], ["z1", "z2"])

    def test_compare_converts_units_and_supports_all_reference_methods(self):
        readings = [
            {"entity_id": "sensor.c", "category": "temperature", "value": 20, "unit": "°C"},
            {"entity_id": "sensor.f", "category": "temperature", "value": 71.6, "unit": "°F"},
        ]
        master = calibration.compare(readings, "temperature", "master", master="sensor.c")
        self.assertAlmostEqual(master[1]["target"], 68)
        self.assertAlmostEqual(master[1]["difference"], -3.6)
        mean = calibration.compare(readings, "temperature", "mean")
        self.assertAlmostEqual(mean[0]["target"], 21)
        manual = calibration.compare(readings, "temperature", "manual", reference=293.15, unit="K")
        self.assertAlmostEqual(manual[0]["target"], 20)
        with self.assertRaises(ValueError):
            calibration.compare(readings, "temperature", "manual", reference=float("nan"), unit="°C")

    def test_invalid_snapshots_and_ignored_sensors_do_not_calibrate_area(self):
        participants = [
            {"entity_id": "sensor.one", "category": "humidity", "area_id": "a",
             "zone_ids": ["z"], "disabled": False},
            {"entity_id": "sensor.two", "category": "humidity", "area_id": "a",
             "zone_ids": ["z"], "disabled": False},
        ]
        readings = calibration.snapshot(participants, {
            "sensor.one": SimpleNamespace(state="45", attributes={"unit_of_measurement": "%"}),
            "sensor.two": SimpleNamespace(state="unavailable", attributes={"unit_of_measurement": "%"}),
        })
        self.assertIsNotNone(readings[1]["error"])
        with self.assertRaises(ValueError):
            calibration.compare(readings, "humidity", "mean")
        self.assertEqual(calibration.completed_groups(readings, {
            "sensor.one": "manual", "sensor.two": "ignored",
        }), [])
        readings[1].update(value=46, unit="%", error=None)
        self.assertEqual(calibration.completed_groups(readings, {
            "sensor.one": "manual", "sensor.two": "correct",
        }), [("z", "a", "humidity")])
