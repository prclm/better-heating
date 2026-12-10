"""Persistent calibration sessions."""

import asyncio
import logging
import math
from copy import deepcopy
from datetime import datetime, timezone

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .calibration import associations, compare, completed_groups, eligible_sensors, snapshot, utc_now
from .const import DOMAIN
from .onboarding import discover_areas, discover_entities

_LOGGER = logging.getLogger(__name__)

# These Zigbee2MQTT models document additive offsets for both measurements.
_SUPPORTED_SONOFF_MODELS = frozenset({
    "SNZB-02B", "SNZB-02D", "SNZB-02DR2", "SNZB-02P", "SNZB-02WD",
})


class CalibrationManager:
    """Keep calibration state independent of the sidebar's lifetime."""

    def __init__(self, hass, get_model):
        self.hass = hass
        self.get_model = get_model
        self.store = Store(hass, 1, f"{DOMAIN}.calibration")
        self.data = {"entries": {}, "session": None}
        self.lock = asyncio.Lock()
        self._cancel_timer = None
        self._timer_token = None
        self._listeners = set()

    def add_listener(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _notify(self):
        for listener in tuple(self._listeners):
            listener()

    def group(self, entry_id, zone, area, category):
        key = f"{zone}:{area}:{category}"
        return self.data["entries"].get(entry_id, {}).get("groups", {}).get(key, {})

    async def sync_groups(self, entry_id):
        async with self.lock:
            model = self.get_model(entry_id)
            expected = {
                f'{zone["id"]}:{area}:{category}'
                for zone in (model or {}).get("zones", [])
                for area in zone.get("area_ids", [])
                for category in ("temperature", "humidity")
            }
            updated = deepcopy(self.data)
            groups = updated["entries"].get(entry_id, {}).get("groups", {})
            obsolete = set(groups) - expected
            if obsolete:
                for key in obsolete:
                    del groups[key]
                await self.store.async_save(updated)
                self.data = updated
                self._notify()

    async def set_interval(self, entry_id, zone, area, category, days):
        if (isinstance(days, bool) or not isinstance(days, (int, float)) or not math.isfinite(days)
                or int(days) != days or not 1 <= days <= 3650):
            raise ValueError("Calibration interval must be a whole number between 1 and 3650 days")
        async with self.lock:
            model = self.get_model(entry_id)
            if not model or category not in ("temperature", "humidity") or not any(
                item["id"] == zone and area in item.get("area_ids", []) for item in model["zones"]
            ):
                raise ValueError("Heating zone or area is unavailable")
            updated = deepcopy(self.data)
            entry = updated["entries"].setdefault(entry_id, {"groups": {}})
            group = entry["groups"].setdefault(f"{zone}:{area}:{category}", {})
            group["interval"] = int(days)
            await self.store.async_save(updated)
            self.data = updated
            self._notify()

    async def load(self):
        saved = await self.store.async_load()
        if saved is not None:
            self.data = saved
        session = self.data.get("session")
        if session and session["phase"] == "waiting":
            end = datetime.fromisoformat(session["end"])
            if end <= utc_now():
                session["phase"] = "missed"
                session["error"] = "Home Assistant was not running when the timer ended. Repeat the measurement."
                await self.store.async_save(self.data)
            else:
                self._schedule(end)

    def _schedule(self, end):
        if self._cancel_timer:
            self._cancel_timer()
        token = self._timer_token = object()

        @callback
        def capture(_now):
            self.hass.async_create_task(self.capture(token))

        self._cancel_timer = async_track_point_in_utc_time(self.hass, capture, end)

    def stop(self):
        self._timer_token = None
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None

    def participants(self, entry_id):
        model = self.get_model(entry_id)
        if model is None:
            raise ValueError("Heating system is unavailable")
        return eligible_sensors(model, discover_entities(self.hass), discover_areas(self.hass)[0])

    def view(self, entry_id):
        state = self.data["entries"].get(entry_id, {})
        session = self.data.get("session")
        displayed = deepcopy(session) if session and session["entry_id"] == entry_id else None
        if displayed and displayed["phase"] == "results":
            for result in displayed["results"]:
                mapping = self._automatic_mapping(session, result["entity_id"])
                if mapping:
                    try:
                        result["automatic"] = self._automatic_proposal(session, result["entity_id"], mapping)
                    except ValueError as err:
                        result["automatic"] = {"error": str(err)}
        return {
            "participants": snapshot(self.participants(entry_id), self.hass.states),
            "groups": deepcopy(state.get("groups", {})),
            "session": displayed,
            "busy": bool(session and session["entry_id"] != entry_id),
        }

    def _automatic_mapping(self, session, entity_id):
        """Recognize verified Zigbee2MQTT sensor and calibration entity identities."""
        registry = er.async_get(self.hass)
        entities = registry.entities.values()
        source = next((item for item in entities if item.entity_id == entity_id), None)
        reading = next((item for item in session["readings"]
                        if item["entity_id"] == entity_id and not item.get("error")), None)
        if not source or not reading or source.platform != "mqtt" or not source.device_id or source.disabled_by:
            return None
        device = dr.async_get(self.hass).async_get(source.device_id)
        if (not device or device.manufacturer != "SONOFF"
                or getattr(device, "model_id", None) not in _SUPPORTED_SONOFF_MODELS):
            return None
        identity = source.unique_id or ""
        identifiers = [
            value.removeprefix("zigbee2mqtt_")
            for domain, value in device.identifiers
            if domain == "mqtt" and value.startswith("zigbee2mqtt_")
        ]
        prefixes = [f'{identifier}_{reading["category"]}_' for identifier in identifiers]
        prefixes = [prefix for prefix in prefixes if identity.startswith(prefix) and identity[len(prefix):]]
        if len(prefixes) != 1:
            return None
        prefix = prefixes[0]
        expected = f'{prefix}calibration_{identity[len(prefix):]}'
        matches = [
            item for item in entities if item.domain == "number" and item.platform == "mqtt"
            and item.device_id == source.device_id and item.config_entry_id == source.config_entry_id
            and item.unique_id == expected and not item.disabled_by
        ]
        return matches[0].entity_id if len(matches) == 1 else None

    def _automatic_proposal(self, session, entity_id, target):
        if entity_id in session.get("write_attempts", {}):
            raise ValueError("A write was already attempted; verify the device or repeat the measurement.")
        reading = next(item for item in session["readings"] if item["entity_id"] == entity_id and not item.get("error"))
        result = next(item for item in session["results"] if item["entity_id"] == entity_id)
        eligible = next((item for item in self.participants(session["entry_id"])
                         if item["entity_id"] == entity_id and item["category"] == reading["category"]), None)
        if (not eligible or eligible["disabled"] or eligible["category"] != reading["category"]
                or associations(eligible) != associations(reading)):
            raise ValueError("Sensor assignment changed; repeat the measurement.")
        live = snapshot([reading], self.hass.states)[0]
        if live["error"] or live["unit"] != reading["unit"] or live["value"] != reading["value"]:
            raise ValueError("Sensor reading changed; repeat the measurement before writing.")
        state = self.hass.states.get(target)
        unit = "°C" if reading["category"] == "temperature" else "%"
        if not state or state.attributes.get("unit_of_measurement") != unit:
            raise ValueError("Calibration number is unavailable or has an unsupported unit.")
        baseline = session.get("offset_baselines", {}).get(entity_id)
        if (not baseline or baseline["entity_id"] != target
                or baseline["state"] != state.state
                or baseline["last_changed"] != state.last_changed.isoformat()):
            raise ValueError("Calibration offset changed or was unavailable at measurement; repeat the measurement.")
        if not baseline.get("sensor_last_changed"):
            raise ValueError("Sensor has not reported since the offset changed; repeat the measurement after a fresh report.")
        sensor = self.hass.states.get(entity_id)
        if not sensor or sensor.last_changed.isoformat() != baseline["sensor_last_changed"]:
            raise ValueError("Sensor reading changed; repeat the measurement before writing.")
        try:
            current = float(state.state)
            minimum = float(state.attributes["min"])
            maximum = float(state.attributes["max"])
            step = float(state.attributes["step"])
        except (ValueError, TypeError, KeyError) as err:
            raise ValueError("Calibration number has invalid value or limits.") from err
        if not all(math.isfinite(value) for value in (current, minimum, maximum, step)) or step <= 0 or minimum > maximum:
            raise ValueError("Calibration number has invalid value or limits.")
        correction = result["difference"]
        if reading["category"] == "temperature" and reading["unit"] == "°F":
            correction *= 5 / 9
        proposed = current + correction
        if not math.isfinite(proposed):
            raise ValueError("Proposed offset is not finite.")
        steps = (proposed - minimum) / step
        if (not minimum <= current <= maximum or not minimum <= proposed <= maximum
                or not math.isclose(steps, round(steps), abs_tol=1e-7)):
            raise ValueError("Proposed offset is outside the number's range or step.")
        if math.isclose(proposed, current, abs_tol=1e-9):
            raise ValueError("No offset change is needed; confirm the sensor is already correct.")
        return {
            "entity_id": target, "current": current,
            "proposed": round(minimum + round(steps) * step, 8), "unit": unit,
            "last_updated": state.last_updated.isoformat(),
        }

    async def apply_automatic(self, entry_id, entity_id, confirmed):
        """Send a confirmed offset only once and wait for the MQTT state to acknowledge it."""
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "results":
                raise ValueError("No readings are available")
            if entity_id not in {item["entity_id"] for item in session["results"]}:
                raise ValueError("Choose a reference before applying a correction")
            target = self._automatic_mapping(session, entity_id)
            if not target:
                raise ValueError("A supported calibration entity is no longer available")
            proposal = self._automatic_proposal(session, entity_id, target)
            if proposal != confirmed:
                raise ValueError("Calibration value changed; review the new proposal.")
            updated = deepcopy(self.data)
            updated["session"].setdefault("write_attempts", {})[entity_id] = proposal
            updated["session"]["decisions"].pop(entity_id, None)
            await self.store.async_save(updated)
            self.data = updated
            if (self._automatic_mapping(session, entity_id) != target
                    or self._automatic_proposal(session, entity_id, target) != proposal):
                raise ValueError("Calibration changed before the write; verify the device and repeat the measurement.")
            await self.hass.services.async_call(
                "number", "set_value", {"entity_id": target, "value": proposal["proposed"]}, blocking=True,
            )
            for _ in range(40):
                current = self.hass.states.get(target)
                try:
                    acknowledged = (
                        current is not None
                        and current.last_updated.isoformat() != proposal["last_updated"]
                        and math.isclose(float(current.state), proposal["proposed"], abs_tol=1e-7)
                    )
                except (TypeError, ValueError):
                    acknowledged = False
                if acknowledged:
                    updated = deepcopy(self.data)
                    updated["session"]["decisions"][entity_id] = "applied"
                    await self.store.async_save(updated)
                    self.data = updated
                    return
                await asyncio.sleep(0.5)
            raise ValueError("No device acknowledgment received; verify the offset manually or repeat the measurement.")

    def _learning_switches(self, entity_ids):
        """Find BT pause switches through their configuration and identities."""
        registry = er.async_get(self.hass)
        entities = list(registry.entities.values())
        switches = []
        for entry in self.hass.config_entries.async_entries("better_thermostat"):
            settings = {**entry.data, **entry.options}
            sources = {settings.get("temperature_sensor"), settings.get("humidity_sensor")}
            if not sources.intersection(entity_ids):
                continue
            climates = [
                entity for entity in entities
                if entity.platform == "better_thermostat" and entity.domain == "climate"
                and entity.config_entry_id == entry.entry_id
            ]
            if len(climates) != 1 or not climates[0].unique_id:
                raise ValueError(f"Cannot identify the Better Thermostat for {entry.title}")
            matches = [
                entity for entity in entities
                if entity.platform == "better_thermostat" and entity.domain == "switch"
                and entity.config_entry_id == entry.entry_id
                and entity.unique_id == f"{climates[0].unique_id}_pause_learning"
                and entity.disabled_by is None
            ]
            if len(matches) != 1:
                raise ValueError(f"Cannot identify the pause-learning switch for {entry.title}")
            state = self.hass.states.get(matches[0].entity_id)
            if not state or state.state not in ("on", "off"):
                raise ValueError(f"Pause-learning switch for {entry.title} is unavailable")
            switches.append({
                "entity_id": matches[0].entity_id, "original": state.state,
                "status": "unchanged" if state.state == "on" else "pending",
                "last_changed": None, "before_changed": state.last_changed.isoformat(),
            })
        return switches

    async def prepare(self, entry_id, entity_ids, pause_learning=False):
        async with self.lock:
            if self.data.get("session"):
                raise ValueError("A calibration session is already active")
            if not entity_ids or len(entity_ids) != len(set(entity_ids)):
                raise ValueError("Select one or more distinct sensors")
            available = snapshot(self.participants(entry_id), self.hass.states)
            if any(not any(item["entity_id"] == entity_id and not item["error"] for item in available)
                   for entity_id in entity_ids):
                raise ValueError("A selected sensor is not available for calibration")
            switches = self._learning_switches(entity_ids) if pause_learning else []
            updated = deepcopy(self.data)
            updated["session"] = {
                "entry_id": entry_id,
                "phase": "preparation",
                "participants": [item for item in available if item["entity_id"] in entity_ids],
                "readings": [], "references": {}, "results": [], "decisions": {},
                "end": None, "error": None, "learning_switches": switches,
            }
            await self.store.async_save(updated)
            self.data = updated
            for switch in switches:
                if switch["status"] != "pending":
                    continue
                state = self.hass.states.get(switch["entity_id"])
                if (not state or state.state != "off"
                        or state.last_changed.isoformat() != switch["before_changed"]):
                    raise ValueError(f"Pause-learning switch changed: {switch['entity_id']}")
                await self.hass.services.async_call(
                    "switch", "turn_on", {"entity_id": switch["entity_id"]}, blocking=True,
                )
                state = self.hass.states.get(switch["entity_id"])
                if not state or state.state != "on":
                    raise ValueError(f"Could not pause learning for {switch['entity_id']}")
                switch["status"] = "paused"
                switch["last_changed"] = state.last_changed.isoformat()
                await self.store.async_save(self.data)

    async def _restore_learning(self, session):
        """Restore only states which have not changed since we paused them."""
        for switch in session.get("learning_switches", []):
            if switch["status"] in ("unchanged", "restored"):
                continue
            state = self.hass.states.get(switch["entity_id"])
            if not state or state.state not in ("on", "off"):
                raise ValueError(f"Cannot restore learning: {switch['entity_id']} is unavailable")
            if state.state == "off":
                switch["status"] = "restored"
                await self.store.async_save(self.data)
                continue
            if switch["status"] != "paused" or state.last_changed.isoformat() != switch["last_changed"]:
                raise ValueError(
                    f"Cannot safely restore {switch['entity_id']}; verify and restore its previous state manually"
                )
            await self.hass.services.async_call(
                "switch", "turn_off", {"entity_id": switch["entity_id"]}, blocking=True,
            )
            state = self.hass.states.get(switch["entity_id"])
            if not state or state.state != "off":
                raise ValueError(f"Could not restore learning for {switch['entity_id']}")
            switch["status"] = "restored"
            await self.store.async_save(self.data)

    def _session(self, entry_id):
        session = self.data.get("session")
        if not session or session["entry_id"] != entry_id:
            raise ValueError("No calibration session for this heating system")
        return session

    def _learning_still_paused(self, switch):
        state = self.hass.states.get(switch["entity_id"])
        expected = switch["before_changed"] if switch["status"] == "unchanged" else switch["last_changed"]
        return (
            state is not None and state.state == "on" and expected is not None
            and state.last_changed.isoformat() == expected
        )

    async def start_timer(self, entry_id, end):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] not in ("preparation", "results", "missed"):
                raise ValueError("The timer cannot be started in this phase")
            if any(item["status"] == "pending" for item in session.get("learning_switches", [])):
                raise ValueError("Learning was not paused successfully; cancel and restore it before retrying")
            if any(not self._learning_still_paused(item) for item in session.get("learning_switches", [])):
                raise ValueError("A learning switch changed; cancel and review it before retrying")
            try:
                deadline = datetime.fromisoformat(end)
            except (TypeError, ValueError) as err:
                raise ValueError("Invalid end time") from err
            if deadline.tzinfo is None:
                raise ValueError("End time must include a time zone")
            deadline = deadline.astimezone(timezone.utc)
            if deadline <= utc_now():
                raise ValueError("End time must be in the future")
            updated = deepcopy(self.data)
            updated["session"].update(phase="waiting", end=deadline.isoformat(), error=None,
                                      readings=[], references={}, results=[], decisions={}, write_attempts={},
                                      offset_baselines={})
            await self.store.async_save(updated)
            self.data = updated
            self._schedule(deadline)

    async def capture(self, token=None):
        async with self.lock:
            session = self.data.get("session")
            if (token is not None and token is not self._timer_token
                    or not session or session["phase"] != "waiting"):
                return
            updated = deepcopy(self.data)
            updated["session"]["readings"] = snapshot(session["participants"], self.hass.states)
            updated["session"]["offset_baselines"] = {}
            for reading in updated["session"]["readings"]:
                target = self._automatic_mapping(updated["session"], reading["entity_id"])
                state = self.hass.states.get(target) if target else None
                if state and state.state not in ("unknown", "unavailable"):
                    sensor = self.hass.states.get(reading["entity_id"])
                    reported = getattr(sensor, "last_reported", None)
                    sensor_changed = getattr(sensor, "last_changed", None)
                    updated["session"]["offset_baselines"][reading["entity_id"]] = {
                        "entity_id": target, "state": state.state,
                        "last_changed": state.last_changed.isoformat(),
                        "sensor_last_changed": (
                            sensor_changed.isoformat()
                            if reported and sensor_changed and reported > state.last_changed else None
                        ),
                    }
            updated["session"]["phase"] = "results"
            updated["session"]["end"] = None
            if any(not self._learning_still_paused(item) for item in session.get("learning_switches", [])):
                updated["session"]["error"] = "A learning switch changed during the measurement; review its state."
            try:
                await self.store.async_save(updated)
            except (HomeAssistantError, OSError):
                _LOGGER.exception("Could not save calibration measurements")
                session["phase"] = "missed"
                session["error"] = "Could not save the readings. Repeat the measurement."
                self._cancel_timer = None
                self._timer_token = None
                return
            self.data = updated
            self._cancel_timer = None
            self._timer_token = None

    async def set_reference(self, entry_id, category, method, reference=None, unit=None, master=None):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "results":
                raise ValueError("No readings are available")
            if any(
                item["category"] == category and item.get("error")
                and session["decisions"].get(item["entity_id"]) != "ignored"
                for item in session["readings"]
            ):
                raise ValueError("Ignore unavailable sensors explicitly or repeat the measurement")
            result = compare(
                [item for item in session["readings"]
                 if session["decisions"].get(item["entity_id"]) != "ignored"],
                category, method, reference=reference, unit=unit, master=master,
            )
            updated = deepcopy(self.data)
            session = updated["session"]
            session["references"][category] = {
                "method": method, "reference": reference, "unit": unit, "master": master,
            }
            affected = {item["entity_id"] for item in session["readings"] if item["category"] == category}
            session["results"] = [item for item in session["results"] if item["entity_id"] not in affected] + result
            for entity_id in affected:
                if session["decisions"].get(entity_id) != "ignored":
                    session["decisions"].pop(entity_id, None)
            await self.store.async_save(updated)
            self.data = updated

    async def decide(self, entry_id, entity_id, decision):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "results":
                raise ValueError("No readings are available")
            if decision not in ("manual", "correct", "ignored", "include"):
                raise ValueError("Unsupported sensor action")
            if entity_id not in {item["entity_id"] for item in session["readings"]}:
                raise ValueError("Sensor is not part of this session")
            if decision == "include" and session["decisions"].get(entity_id) != "ignored":
                raise ValueError("Sensor is not ignored")
            if decision in ("manual", "correct") and entity_id not in {item["entity_id"] for item in session["results"]}:
                raise ValueError("Choose a reference before confirming a sensor")
            updated = deepcopy(self.data)
            updated_session = updated["session"]
            if decision == "include":
                updated_session["decisions"].pop(entity_id)
            else:
                updated_session["decisions"][entity_id] = decision
            if decision in ("ignored", "include"):
                categories = {item["category"] for item in session["readings"] if item["entity_id"] == entity_id}
                affected = {item["entity_id"] for item in session["readings"] if item["category"] in categories}
                updated_session["results"] = [item for item in session["results"] if item["entity_id"] not in affected]
                for category in categories:
                    updated_session["references"].pop(category, None)
                for other in affected - {entity_id}:
                    if updated_session["decisions"].get(other) != "ignored":
                        updated_session["decisions"].pop(other, None)
            await self.store.async_save(updated)
            self.data = updated

    async def finish(self, entry_id):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "results":
                raise ValueError("Calibration has not been measured")
            await self._restore_learning(session)
            model = self.get_model(entry_id)
            if model is None:
                raise ValueError("Heating system is unavailable")
            current = {
                (zone["id"], area_id)
                for zone in model["zones"] for area_id in zone.get("area_ids", [])
            }
            updated = deepcopy(self.data)
            entry = updated["entries"].setdefault(entry_id, {"groups": {}})
            now = utc_now().isoformat()
            eligible = {(item["entity_id"], item["category"]): item for item in self.participants(entry_id)}
            all_groups = {
                (zone, area, item["category"])
                for item in session["readings"] for zone, area in associations(item)
            }
            completed = set()
            for zone, area, category in completed_groups(session["readings"], session["decisions"]):
                relevant = [
                    item for item in session["readings"]
                    if (zone, area) in associations(item) and item["category"] == category
                ]
                still_assigned = all(
                    (sensor := eligible.get((item["entity_id"], category))) is not None
                    and (zone, area) in associations(sensor)
                    and not sensor["disabled"]
                    for item in relevant
                )
                if (zone, area) in current and still_assigned:
                    key = f"{zone}:{area}:{category}"
                    group = entry["groups"].setdefault(key, {})
                    group["last"] = now
                    completed.add((zone, area, category))
            updated["session"] = None
            await self.store.async_save(updated)
            self.data = updated
            self._notify()
            return [
                {"zone_id": zone, "area_id": area, "category": category}
                for zone, area, category in sorted(all_groups - completed)
            ]

    async def cancel(self, entry_id):
        async with self.lock:
            session = self._session(entry_id)
            await self._restore_learning(session)
            updated = deepcopy(self.data)
            updated["session"] = None
            await self.store.async_save(updated)
            self.data = updated
            self.stop()

    async def remove_entry(self, entry_id):
        """Remove an entry without losing manual learning-restoration instructions."""
        async with self.lock:
            session = self.data.get("session")
            if session and session["entry_id"] == entry_id:
                try:
                    await self._restore_learning(session)
                except (ValueError, HomeAssistantError, OSError) as err:
                    remaining = [
                        f'{item["entity_id"]} (previously {item["original"]})'
                        for item in session.get("learning_switches", [])
                        if item["status"] not in ("unchanged", "restored")
                    ]
                    _LOGGER.warning("Learning restoration failed for removed system %s: %s", entry_id, err)
                    ir.async_create_issue(
                        self.hass, DOMAIN, f"learning_recovery:{entry_id}",
                        is_fixable=False, is_persistent=True, severity=ir.IssueSeverity.WARNING,
                        translation_key="learning_recovery",
                        translation_placeholders={"switches": ", ".join(remaining), "reason": str(err)},
                    )
            updated = deepcopy(self.data)
            if session and session["entry_id"] == entry_id:
                updated["session"] = None
            updated["entries"].pop(entry_id, None)
            await self.store.async_save(updated)
            self.data = updated
            if session and session["entry_id"] == entry_id:
                self.stop()
