"""Persistent calibration sessions."""

import asyncio
import logging
import math
from copy import deepcopy
from datetime import datetime, timezone

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .calibration import _canonical, associations, compare, completed_groups, eligible_sensors, snapshot, utc_now
from .const import DOMAIN
from .onboarding import discover_areas, discover_entities

_LOGGER = logging.getLogger(__name__)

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
        self._cancel_live_watch = None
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
        if session and session["phase"] != "live":
            session["phase"] = "legacy"
            session["end"] = None
            await self.store.async_save(self.data)
        elif session:
            self._watch_live(session)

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
        if self._cancel_live_watch:
            self._cancel_live_watch()
            self._cancel_live_watch = None

    def _watch_live(self, session):
        if self._cancel_live_watch:
            self._cancel_live_watch()
            self._cancel_live_watch = None
        entity_ids = {item["entity_id"] for item in session["participants"]}
        if not entity_ids:
            return

        @callback
        def changed(_event):
            self.hass.async_create_task(self.refresh_live(session["entry_id"]))

        self._cancel_live_watch = async_track_state_change_event(self.hass, entity_ids, changed)

    def participants(self, entry_id):
        model = self.get_model(entry_id)
        if model is None:
            raise ValueError("Heating system is unavailable")
        return eligible_sensors(model, discover_entities(self.hass), discover_areas(self.hass)[0])

    def view(self, entry_id):
        state = self.data["entries"].get(entry_id, {})
        session = self.data.get("session")
        displayed = deepcopy(session) if session and session["entry_id"] == entry_id else None
        return {
            "participants": snapshot(self.participants(entry_id), self.hass.states),
            "candidates": self.candidates(),
            "groups": deepcopy(state.get("groups", {})),
            "session": displayed,
            "busy": bool(session and session["entry_id"] != entry_id),
        }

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
            if len(entity_ids) != len(set(entity_ids)):
                raise ValueError("Select distinct sensors")
            available = snapshot(self.participants(entry_id), self.hass.states)
            if any(not any(item["entity_id"] == entity_id for item in available)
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
            self._watch_live(self.data["session"])
            await self._pause_switches(self.data["session"])

    async def _pause_switches(self, session):
        for switch in session["learning_switches"]:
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

    def candidates(self):
        result = []
        for item in discover_entities(self.hass):
            if item["domain"] != "sensor":
                continue
            category = item["device_class"]
            state = self.hass.states.get(item["entity_id"])
            unit = state.attributes.get("unit_of_measurement") if state else None
            if not category:
                category = "temperature" if unit in ("°C", "°F", "K") else "humidity" if unit == "%" else None
            if category in ("temperature", "humidity"):
                result.append({"entity_id": item["entity_id"], "name": item["name"],
                               "category": category, "disabled": item["disabled"], "associations": []})
        return result

    async def begin_live(self, entry_id, pause_learning):
        ids = list(dict.fromkeys(item["entity_id"] for item in self.participants(entry_id)))
        await self.prepare(entry_id, ids, pause_learning)
        async with self.lock:
            updated = deepcopy(self.data)
            updated["session"].update(
                phase="live", pause_learning=pause_learning,
                tolerances={"temperature": 0.1, "humidity": 1.0},
                confirmations={}, confirmed_readings={}, targets={}, seen_targets={},
            )
            await self.store.async_save(updated)
            self.data = updated
            self._watch_live(self.data["session"])

    async def live_participant(self, entry_id, entity_id, category, add):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "live":
                raise ValueError("No live calibration session")
            key = (entity_id, category)
            existing = {(item["entity_id"], item["category"]) for item in session["participants"]}
            if add:
                if key in existing:
                    raise ValueError("Sensor already participates")
                item = next((item for item in self.participants(entry_id) if
                             (item["entity_id"], item["category"]) == key), None)
                item = item or next((item for item in self.candidates() if
                                     (item["entity_id"], item["category"]) == key), None)
                if not item or item["disabled"]:
                    raise ValueError("Sensor is not available for selection")
                switches = self._learning_switches([entity_id]) if session["pause_learning"] else []
                known = {switch["entity_id"] for switch in session["learning_switches"]}
                switches = [switch for switch in switches if switch["entity_id"] not in known]
                updated = deepcopy(self.data)
                updated["session"]["participants"].append(item)
                updated["session"]["learning_switches"].extend(switches)
                await self.store.async_save(updated)
                self.data = updated
                await self._pause_switches(self.data["session"])
            else:
                if key not in existing:
                    raise ValueError("Sensor does not participate")
                updated = deepcopy(self.data)
                active = updated["session"]
                active["participants"] = [item for item in active["participants"]
                                          if (item["entity_id"], item["category"]) != key]
                active["confirmations"].pop(f"{category}:{entity_id}", None)
                active.get("confirmed_readings", {}).pop(f"{category}:{entity_id}", None)
                await self.store.async_save(updated)
                self.data = updated
            self._watch_live(self.data["session"])

    async def live_reference(self, entry_id, category, method, reference, unit, master, tolerance):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "live" or category not in ("temperature", "humidity"):
                raise ValueError("No live calibration session for this category")
            if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance) or tolerance < 0:
                raise ValueError("Tolerance must be a non-negative finite number")
            readings = snapshot(session["participants"], self.hass.states)
            results = compare(readings, category, method, reference=None if method == "mean" else reference,
                              unit=unit, master=master)
            if method == "mean":
                reference = _canonical(category, results[0]["target"], results[0]["unit"])
                unit = "°C" if category == "temperature" else "%"
                master = None
            new_reference = {"method": method, "reference": reference, "unit": unit, "master": master}
            updated = deepcopy(self.data)
            active = updated["session"]
            if (session["references"].get(category) != new_reference
                    or session["tolerances"][category] != tolerance):
                by_entity = {item["entity_id"]: item for item in results}
                for reading in readings:
                    if reading["category"] != category:
                        continue
                    key = f'{category}:{reading["entity_id"]}'
                    result = by_entity.get(reading["entity_id"])
                    if result:
                        target = _canonical(category, result["target"], result["unit"])
                        difference = abs(_canonical(category, result["actual"], result["unit"]) - target)
                        active.setdefault("seen_targets", {})[key] = target
                    if not result or difference > tolerance + 1e-9:
                        active["confirmations"][key] = False
                        active.get("confirmed_readings", {}).pop(key, None)
            active["references"][category] = new_reference
            active["tolerances"][category] = tolerance
            await self.store.async_save(updated)
            self.data = updated

    async def live_confirm(self, entry_id, entity_id, category, confirmed):
        async with self.lock:
            await self._refresh_live_locked(entry_id)
            session = self._session(entry_id)
            if session["phase"] != "live" or not isinstance(confirmed, bool):
                raise ValueError("Invalid confirmation")
            if not any(item["entity_id"] == entity_id and item["category"] == category
                       for item in session["results"]):
                raise ValueError("Sensor has no valid comparison")
            updated = deepcopy(self.data)
            active = updated["session"]
            key = f"{category}:{entity_id}"
            active["confirmations"][key] = confirmed
            if confirmed:
                reading = next(item for item in active["readings"] if
                               item["entity_id"] == entity_id and item["category"] == category)
                eligible = self.participants(entry_id)
                active.setdefault("confirmed_readings", {})[key] = self._reading_identity(reading, eligible)
            else:
                active.setdefault("confirmed_readings", {}).pop(key, None)
            await self.store.async_save(updated)
            self.data = updated

    @staticmethod
    def _reading_identity(reading, eligible):
        current = next((item for item in eligible if item["entity_id"] == reading["entity_id"]
                        and item["category"] == reading["category"]), None)
        return {
            "value": reading["value"], "unit": reading["unit"], "error": reading["error"],
            "associations": sorted([list(item) for item in associations(reading)]),
            "current_associations": sorted([list(item) for item in associations(current)]) if current else [],
            "disabled": current["disabled"] if current else reading["disabled"],
        }

    async def refresh_live(self, entry_id):
        async with self.lock:
            await self._refresh_live_locked(entry_id)

    async def _refresh_live_locked(self, entry_id):
        session = self.data.get("session")
        if not session or session["entry_id"] != entry_id or session["phase"] != "live":
            return
        updated = deepcopy(self.data)
        active = updated["session"]
        active["readings"] = snapshot(active["participants"], self.hass.states)
        active["results"] = []
        active["reference_errors"] = {}
        active.setdefault("seen_targets", {})
        evidence = active.setdefault("confirmed_readings", {})
        eligible = self.participants(entry_id)
        active["learning_changed"] = any(
            item["status"] != "pending" and not self._learning_still_paused(item)
            for item in active["learning_switches"]
        )
        for reading in active["readings"]:
            key = f'{reading["category"]}:{reading["entity_id"]}'
            if active["confirmations"].get(key) and evidence.get(key) != self._reading_identity(reading, eligible):
                active["confirmations"][key] = False
                evidence.pop(key, None)
        for category in ("temperature", "humidity"):
            valid = [item for item in active["readings"] if item["category"] == category and not item["error"]]
            ref = active["references"].get(category)
            if not ref and valid:
                ref = {"method": "mean" if len(valid) > 1 else "master",
                       "reference": None, "unit": None, "master": valid[0]["entity_id"]}
                active["references"][category] = ref
            if not ref:
                continue
            try:
                if ref["method"] == "mean" and ref.get("reference") is None:
                    target = session["targets"].get(category) if session["references"].get(category) else None
                    if target is None:
                        initial = compare(active["readings"], category, "mean")
                        target = _canonical(category, initial[0]["target"], initial[0]["unit"])
                    ref.update(reference=target, unit="°C" if category == "temperature" else "%", master=None)
                results = compare(active["readings"], category, **ref)
            except ValueError as err:
                active["reference_errors"][category] = str(err)
                continue
            target = _canonical(category, results[0]["target"], results[0]["unit"])
            for result in results:
                result["category"] = category
                key = f'{category}:{result["entity_id"]}'
                difference = abs(_canonical(category, result["actual"], result["unit"]) - target)
                within = difference <= active["tolerances"][category] + 1e-9
                previous = active["seen_targets"].get(key)
                if key not in active["confirmations"]:
                    active["confirmations"][key] = False
                elif previous is not None and not math.isclose(previous, target, abs_tol=1e-9) and not within:
                    active["confirmations"][key] = False
                    evidence.pop(key, None)
                active["seen_targets"][key] = target
            active["targets"][category] = target
            active["results"].extend(results)
        # Measurements are transient; only reference defaults and confirmation changes need durable writes.
        if (active["confirmations"] != session["confirmations"]
                or active["references"] != session["references"]
                or evidence != session.get("confirmed_readings", {})):
            await self.store.async_save(updated)
        self.data = updated

    async def finish_live(self, entry_id):
        async with self.lock:
            session = self._session(entry_id)
            if session["phase"] != "live":
                raise ValueError("No live calibration session")
            await self._restore_learning(session)
            await self._refresh_live_locked(entry_id)
            session = self._session(entry_id)
            eligible = self.participants(entry_id)
            selected = {(item["entity_id"], item["category"]): item for item in session["readings"]}
            results = {(item["entity_id"], item["category"]) for item in session["results"]}
            groups = {}
            for item in eligible:
                for zone, area in associations(item):
                    groups.setdefault((zone, area, item["category"]), []).append(item)
            updated = deepcopy(self.data)
            stored = updated["entries"].setdefault(entry_id, {"groups": {}})["groups"]
            incomplete = []
            for (zone, area, category), sensors in groups.items():
                complete = all(
                    (reading := selected.get((item["entity_id"], category))) is not None
                    and not reading["error"] and not item["disabled"]
                    and (zone, area) in associations(reading)
                    and (item["entity_id"], category) in results
                    and session["confirmations"].get(f'{category}:{item["entity_id"]}', False)
                    for item in sensors
                )
                if complete:
                    stored.setdefault(f"{zone}:{area}:{category}", {})["last"] = utc_now().isoformat()
                else:
                    incomplete.append({"zone_id": zone, "area_id": area, "category": category})
            updated["session"] = None
            await self.store.async_save(updated)
            self.data = updated
            self._notify()
            self.stop()
            return incomplete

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
                                      readings=[], references={}, results=[], decisions={})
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
