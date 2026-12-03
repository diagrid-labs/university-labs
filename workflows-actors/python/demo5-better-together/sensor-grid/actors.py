import logging
import os

import aiohttp
from dapr.actor import Actor, ActorInterface, actormethod

log = logging.getLogger("sensor-grid")

# The input rules, the same in every language of the track. app.py imports them for its own check,
# and the actor checks the reading too.
MIN_HULL_TEMP_C = -273
MAX_HULL_TEMP_C = 2000

# A reading over this temperature (in degrees C) needs a repair.
HULL_TEMP_LIMIT_C = 80.0


# A hull temperature is a number from -273 to 2000. A missing reading is None.
def valid_reading(hull_temp_c: float | None) -> bool:
    return hull_temp_c is not None and MIN_HULL_TEMP_C <= hull_temp_c <= MAX_HULL_TEMP_C


# The contract callers program against. Callers only need this interface, never the class that
# implements it: the proxy turns each call into a request to the sidecar. The name goes in
# @actormethod because the bare @actormethod() leaves the method out of the proxy's lookup
# (SDK 1.19.0); the name is the one callers use through the proxy.
# record_reading and get_status return {"sensorId", "lastReading", "readings", "mode", "repairs"};
# record_reading adds "repairId" when it started a repair. complete_repair is called by the
# HullRepairWorkflow in engineering, through its own copy of this interface.
class HullSensorInterface(ActorInterface):
    @actormethod(name="record_reading")
    async def record_reading(self, hull_temp_c: float) -> dict: ...

    @actormethod(name="complete_repair")
    async def complete_repair(self, result: str) -> None: ...

    @actormethod(name="get_status")
    async def get_status(self) -> dict: ...


# One HullSensor actor exists per sensor ID: node-a1 and node-a2 are two actors, each with its
# own state. Nothing in the app creates them. Dapr activates an actor the first time it is
# called, and runs at most one call per actor at a time (a "turn"). The class name is the actor
# type.
class HullSensor(Actor, HullSensorInterface):
    # Runs when Dapr activates this sensor: on its first call, or on the first call after it was
    # deactivated.
    async def _on_activate(self) -> None:
        log.info("sensor-grid HullSensor %s activated", self.id)

    # Runs when Dapr deactivates this sensor after it has been idle for the idle timeout (15s, set
    # in app.py). The state stays in the actor state store, so nothing is lost.
    async def _on_deactivate(self) -> None:
        log.info("sensor-grid HullSensor %s deactivated", self.id)

    async def record_reading(self, hull_temp_c: float) -> dict:
        # The endpoint validates the reading, but the actor checks it too: anyone can call an
        # actor straight through the sidecar. It uses the same rule as the endpoint.
        if not valid_reading(hull_temp_c):
            raise ValueError(f"hullTempC must be from {MIN_HULL_TEMP_C} to {MAX_HULL_TEMP_C}, got {hull_temp_c}")

        # No other call to this sensor can run between these reads and the writes: that is the turn.
        found, readings = await self._state_manager.try_get_state("readings")
        total = (readings if found else 0) + 1
        found, mode = await self._state_manager.try_get_state("mode")
        mode = mode if found else "active"
        found, repairs = await self._state_manager.try_get_state("repairs")
        repairs = repairs if found else 0
        hot = hull_temp_c > HULL_TEMP_LIMIT_C
        repair_id = None

        if hot and mode == "active":
            # The ID is made from the sensor and its repair count, not from a random value. If this
            # turn fails after engineering has started the repair, nothing below is saved, so the
            # next hot reading asks for the same ID again. engineering refuses an ID that is
            # already running (409), and _start_repair treats that as "already started".
            repair_id = f"repair-{self.id.id}-{repairs + 1}"

            # The call to engineering comes BEFORE the state change. If it fails, it raises: the
            # turn fails and nothing is saved, so the sensor stays active and the next hot reading
            # tries again. The other way round could leave a sensor in maintenance with no repair
            # behind it, and nothing would ever set it back.
            await self._start_repair(repair_id)

            # Same turn: no other call can reach this sensor between the start and the change, so
            # a second hot reading finds the sensor in maintenance and starts no second repair.
            mode = "maintenance"
            repairs += 1
            await self._state_manager.set_state("mode", mode)
            await self._state_manager.set_state("repairs", repairs)
            log.info("sensor-grid HullSensor %s reading %.1f over limit, repair %s started", self.id, hull_temp_c, repair_id)
        elif hot:
            log.info("sensor-grid HullSensor %s reading %.1f over limit, repair already under way", self.id, hull_temp_c)
        else:
            # One decimal, in every language: 42.0, not 42.
            log.info("sensor-grid HullSensor %s reading %.1f, readings %d", self.id, hull_temp_c, total)

        # The SDK saves the state when the method returns, so there is no save_state call here.
        await self._state_manager.set_state("lastReading", hull_temp_c)
        await self._state_manager.set_state("readings", total)
        view = {"sensorId": self.id.id, "lastReading": hull_temp_c, "readings": total, "mode": mode, "repairs": repairs}
        if repair_id is not None:
            view["repairId"] = repair_id
        return view

    # Starts the repair workflow in engineering with service invocation: the request goes to this
    # app's own sidecar, and the dapr-app-id header tells it which app to forward it to. There is
    # no URL or port of engineering in this app, only the sidecar's HTTP port from the environment.
    async def _start_repair(self, repair_id: str) -> None:
        url = f"http://localhost:{os.environ['DAPR_HTTP_PORT']}/repairs"
        # A hung call must not hold this sensor's turn forever: every other call to the sensor
        # waits behind it.
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(
                url,
                json={"repairId": repair_id, "sensorId": self.id.id},
                headers={"dapr-app-id": "engineering"},
            ) as response:
                # 202: started. 409: this repair ID is already running, which counts as started.
                if response.status != 409:
                    response.raise_for_status()

    async def complete_repair(self, result: str) -> None:
        # Setting the same values again changes nothing, so the workflow may retry this call.
        await self._state_manager.set_state("mode", "active")
        await self._state_manager.set_state("lastRepairResult", result)
        log.info("sensor-grid HullSensor %s repair finished with %s, mode active", self.id, result)

    async def get_status(self) -> dict:
        # A sensor that never reported has no state yet. Reading it doesn't create any.
        found_reading, last_reading = await self._state_manager.try_get_state("lastReading")
        found_readings, readings = await self._state_manager.try_get_state("readings")
        found_mode, mode = await self._state_manager.try_get_state("mode")
        found_repairs, repairs = await self._state_manager.try_get_state("repairs")
        return {
            "sensorId": self.id.id,
            "lastReading": last_reading if found_reading else None,
            "readings": readings if found_readings else 0,
            "mode": mode if found_mode else "active",
            "repairs": repairs if found_repairs else 0,
        }
