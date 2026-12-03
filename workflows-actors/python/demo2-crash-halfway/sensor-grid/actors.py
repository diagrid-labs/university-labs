import asyncio
import logging
import re

from dapr.actor import Actor, ActorId, ActorInterface, ActorProxy, actormethod

log = logging.getLogger("sensor-grid")

# The input rules, the same in every language of the track. app.py imports them for its own check,
# and the actor checks the reading too.
MIN_HULL_TEMP_C = -273
MAX_HULL_TEMP_C = 2000

# The firmware of a sensor that never had one installed.
DEFAULT_FIRMWARE = "2.3"

# The nodes of every hub are fixed in code.
NODES = ["node-a1", "node-a2", "node-a3"]

# A firmware version is two numbers with a dot, such as 2.4. [0-9], because \d also matches
# digits of other scripts, and fullmatch, because "$" would also accept a trailing newline.
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+")


def valid_version(version: str | None) -> bool:
    return version is not None and VERSION_PATTERN.fullmatch(version) is not None


# A hull temperature is a number from -273 to 2000. A missing reading is None.
def valid_reading(hull_temp_c: float | None) -> bool:
    return hull_temp_c is not None and MIN_HULL_TEMP_C <= hull_temp_c <= MAX_HULL_TEMP_C


# The contract callers program against. Callers only need this interface, never the class that
# implements it: the proxy turns each call into a request to the sidecar. The name goes in
# @actormethod because the bare @actormethod() leaves the method out of the proxy's lookup
# (SDK 1.19.0); the name is the one callers use through the proxy.
# record_reading and get_status return {"sensorId", "lastReading", "readings", "firmware"};
# install_firmware returns the installed version.
class HullSensorInterface(ActorInterface):
    @actormethod(name="record_reading")
    async def record_reading(self, hull_temp_c: float) -> dict: ...

    @actormethod(name="get_status")
    async def get_status(self) -> dict: ...

    @actormethod(name="install_firmware")
    async def install_firmware(self, version: str) -> str: ...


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
        _, firmware = await self._state_manager.try_get_state("firmware")
        return {
            "sensorId": self.id.id,
            "lastReading": hull_temp_c,
            "readings": total,
            "firmware": firmware or DEFAULT_FIRMWARE,
        }

    async def get_status(self) -> dict:
        # A sensor that never reported has no state yet. Reading it doesn't create any.
        found_reading, last_reading = await self._state_manager.try_get_state("lastReading")
        found_readings, readings = await self._state_manager.try_get_state("readings")
        found_firmware, firmware = await self._state_manager.try_get_state("firmware")
        return {
            "sensorId": self.id.id,
            "lastReading": last_reading if found_reading else None,
            "readings": readings if found_readings else 0,
            "firmware": firmware if found_firmware else DEFAULT_FIRMWARE,
        }

    async def install_firmware(self, version: str) -> str:
        if not valid_version(version):
            raise ValueError("version must look like 2.4")

        # A simulated install. It runs inside this sensor's turn, so no other call to this
        # sensor runs until it is done. If the app stops during these 3 seconds, the version is
        # not saved and the sensor still runs the old firmware.
        await asyncio.sleep(3)

        # Saving the version it already has changes nothing, so a repeated install is harmless.
        # set_state only caches the value; the SDK would save it when the method returns. Save it
        # now, so the log line below is only written once the version is stored.
        await self._state_manager.set_state("firmware", version)
        await self._state_manager.save_state()

        log.info("sensor-grid HullSensor %s firmware %s installed", self.id, version)
        return version


# The contract of the SensorHub actor. A hub owns three sensor nodes.
# rollout_firmware returns {"hubId", "version", "sensors": [{"sensorId", "firmware"}]} and
# get_firmware returns {"hubId", "sensors": [...]}.
class SensorHubInterface(ActorInterface):
    # Installs a firmware version on the hub's nodes, one after the other (about 9 seconds).
    @actormethod(name="rollout_firmware")
    async def rollout_firmware(self, version: str) -> dict: ...

    # Reads the firmware of the hub's nodes.
    @actormethod(name="get_firmware")
    async def get_firmware(self) -> dict: ...


# A hub actor orchestrates a firmware rollout over its three nodes.
#
# This is a hand-made orchestrator, and it has no checkpoint: the position in the loop lives only
# in memory. If the app crashes after the first node, nothing remembers that the rollout was
# running, and nothing finishes it. The workflow in the engineering app does the same rollout
# with a checkpoint after every step.
class SensorHub(Actor, SensorHubInterface):
    async def rollout_firmware(self, version: str) -> dict:
        # One call after the other. Each call is a turn of another actor and takes 3 seconds.
        for node in NODES:
            await self._sensor(node).install_firmware(version)

        # The hub counts its finished rollouts in its own state. A crash before this line
        # leaves no trace of the rollout at all.
        _, rollouts = await self._state_manager.try_get_state("rollouts")
        await self._state_manager.set_state("rollouts", (rollouts or 0) + 1)

        return {"hubId": self.id.id, "version": version, "sensors": await self._read_firmware()}

    async def get_firmware(self) -> dict:
        return {"hubId": self.id.id, "sensors": await self._read_firmware()}

    async def _read_firmware(self) -> list[dict]:
        sensors = []
        for node in NODES:
            status = await self._sensor(node).get_status()
            sensors.append({"sensorId": node, "firmware": status["firmware"]})
        return sensors

    # An actor calls another actor through a proxy, the same way the endpoints do.
    def _sensor(self, node_id: str) -> HullSensorInterface:
        return ActorProxy.create("HullSensor", ActorId(node_id), HullSensorInterface)
