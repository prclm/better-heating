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
            {"entity_id": "sensor.extra", "name": "Extra", "area_id": "living",
             "domain": "sensor", "device_class": "humidity", "disabled": False},
            {"entity_id": "climate.room", "name": "Thermostat", "area_id": "living",
             "domain": "climate", "device_class": "temperature", "disabled": False},
        ]
        areas = [
            {"id": "living", "temperature_entity_id": "sensor.room"},
            {"id": "bedroom", "temperature_entity_id": "sensor.room"},
        ]
        result = calibration.eligible_sensors(model, entities, areas)
        self.assertEqual(len(result), 1)
        self.assertEqual(calibration.associations(result[0]), {
            ("z1", "living"), ("z2", "living"), ("z2", "bedroom"),
        })
        result[0].update(value=20, error=None)
        self.assertEqual(set(calibration.completed_groups(result, {"sensor.room": "correct"})), {
            ("z1", "living", "temperature"), ("z2", "living", "temperature"),
            ("z2", "bedroom", "temperature"),
        })
        self.assertEqual(calibration.eligible_sensors(model, entities, [{"id": "living"}]), [])
        missing = calibration.eligible_sensors(model, entities, [
            {"id": "living", "humidity_entity_id": "sensor.missing"},
        ])
        self.assertEqual(missing[0]["entity_id"], "sensor.missing")
        self.assertEqual(calibration.snapshot(missing, {})[0]["error"], "Sensor is unavailable")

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

    def test_preserves_shared_entity_associations_per_category(self):
        model = {"zones": [{"id": "z1", "area_ids": ["one", "two"]},
                           {"id": "z2", "area_ids": ["one"]}]}
        areas = [
            {"id": "one", "temperature_entity_id": "sensor.shared", "humidity_entity_id": "sensor.shared"},
            {"id": "two", "humidity_entity_id": "sensor.shared"},
        ]
        result = calibration.eligible_sensors(model, [], areas)
        by_category = {item["category"]: item for item in result}
        self.assertEqual(set(by_category), {"temperature", "humidity"})
        self.assertEqual(calibration.associations(by_category["temperature"]), {("z1", "one"), ("z2", "one")})
        self.assertEqual(calibration.associations(by_category["humidity"]), {
            ("z1", "one"), ("z1", "two"), ("z2", "one"),
        })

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
