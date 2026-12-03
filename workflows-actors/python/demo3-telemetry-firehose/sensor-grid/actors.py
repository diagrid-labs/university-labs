import logging

from dapr.actor import Actor, ActorInterface, actormethod

log = logging.getLogger("sensor-grid")

# The input rules, the same in every language of the track. app.py imports them for its own check,
# and the actor checks the reading too.
MIN_HULL_TEMP_C = -273
MAX_HULL_TEMP_C = 2000


# A hull temperature is a number from -273 to 2000. A missing reading is None.
def valid_reading(hull_temp_c: float | None) -> bool:
    return hull_temp_c is not None and MIN_HULL_TEMP_C <= hull_temp_c <= MAX_HULL_TEMP_C


# The contract callers program against. Callers only need this interface, never the class that
# implements it: the proxy turns each call into a request to the sidecar. The name goes in
# @actormethod because the bare @actormethod() leaves the method out of the proxy's lookup
# (SDK 1.19.0); the name is the one callers use through the proxy.
# Both methods return {"sensorId", "lastReading", "readings"}.
class HullSensorInterface(ActorInterface):
    @actormethod(name="record_reading")
    async def record_reading(self, hull_temp_c: float) -> dict: ...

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

        # No other call to this sensor can run between this read and the write: that is the turn.
        found, readings = await self._state_manager.try_get_state("readings")
        total = (readings if found else 0) + 1
        # The SDK saves the state when the method returns, so there is no save_state call here.
        await self._state_manager.set_state("lastReading", hull_temp_c)
        await self._state_manager.set_state("readings", total)

        # One decimal, in every language: 42.0, not 42.
        log.info("sensor-grid HullSensor %s reading %.1f, readings %d", self.id, hull_temp_c, total)
        return {"sensorId": self.id.id, "lastReading": hull_temp_c, "readings": total}

    async def get_status(self) -> dict:
        # A sensor that never reported has no state yet. Reading it doesn't create any.
        found_reading, last_reading = await self._state_manager.try_get_state("lastReading")
        found_readings, readings = await self._state_manager.try_get_state("readings")
        return {
            "sensorId": self.id.id,
            "lastReading": last_reading if found_reading else None,
            "readings": readings if found_readings else 0,
        }
