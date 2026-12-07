import asyncio
import logging
import os
from datetime import timedelta

from dapr.actor import Actor, ActorInterface, actormethod
from dapr.actor.runtime.remindable import Remindable

log = logging.getLogger("sensor-grid")

CURING = "CURING"
AWAITING_INSPECTION = "AWAITING_INSPECTION"
COMPLETED = "COMPLETED"
# A repair that was never started has no stage yet.
NO_STAGE = "NONE"

CURE_TIME = timedelta(seconds=10)


# How long a repair waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the smoke
# test sets 5), and the default is 300 seconds.
def inspection_wait() -> timedelta:
    value = os.environ.get("INSPECTION_TIMEOUT_SECONDS", "")
    seconds = int(value) if value.isdecimal() and int(value) > 0 else 300
    return timedelta(seconds=seconds)


INSPECTION_WAIT = inspection_wait()


# The contract callers program against. The name goes in @actormethod because the bare
# @actormethod() leaves the method out of the proxy's lookup (SDK 1.19.0).
# pass_inspection returns {"ok", "reason"}; get_status returns {"repairId", "sensorId", "stage",
# "result"}.
class HullRepairInterface(ActorInterface):
    @actormethod(name="start")
    async def start(self, sensor_id: str) -> None: ...

    @actormethod(name="pass_inspection")
    async def pass_inspection(self) -> dict: ...

    @actormethod(name="get_status")
    async def get_status(self) -> dict: ...


# A workflow written by hand. One HullRepair actor exists per repair, and it runs the repair as a
# state machine: the `stage` in its state says where the repair is, two reminders move it forward,
# and one unregister stops the reminder that is no longer needed. You write and maintain all of
# that yourself. The same repair as a workflow (hull_repair_workflow in the engineering app) is
# straight-line code.
#
#   start              -> CURING              (reminder CureComplete, 10 s)
#   CureComplete       -> AWAITING_INSPECTION (reminder InspectionTimeout, 300 s)
#   pass_inspection    -> COMPLETED, RESTORED (unregisters InspectionTimeout)
#   InspectionTimeout  -> COMPLETED, ESCALATED
#
# It works, and it survives a restart: reminders live in the Scheduler. But there is no history of
# the steps and no way to ask what the repair is waiting for, except the stage you saved.
#
# Remindable is the interface for actors that receive reminders. The SDK calls receive_reminder
# for every reminder of this actor, so it dispatches on the reminder name.
class HullRepair(Actor, HullRepairInterface, Remindable):
    async def start(self, sensor_id: str) -> None:
        # Starting a repair that already started changes nothing.
        if await self._stage() != NO_STAGE:
            return

        # The drone and the patch run inside this turn, so the call answers after about 2 seconds.
        await asyncio.sleep(1)
        log.info("sensor-grid %s drone dispatched to %s", self.id, sensor_id)
        await asyncio.sleep(1)
        log.info("sensor-grid %s patch applied", self.id)

        # The SDK saves the state when the method returns.
        await self._state_manager.set_state("sensorId", sensor_id)
        await self._state_manager.set_state("stage", CURING)
        await self._schedule_once("CureComplete", CURE_TIME)

    # The SDK calls this when a reminder of this actor fires. The reminder name says which step
    # of the state machine is due.
    async def receive_reminder(
        self,
        name: str,
        state: bytes,
        due_time: timedelta,
        period: timedelta,
        ttl: timedelta | None = None,
    ) -> None:
        if name == "CureComplete":
            await self._cure_complete()
        elif name == "InspectionTimeout":
            await self._inspection_timeout()
        else:
            # A reminder this state machine doesn't know, for example one left from older code.
            log.warning("sensor-grid %s unknown reminder %s", self.id, name)

    # CureComplete fires 10 seconds after start.
    async def _cure_complete(self) -> None:
        # The state machine's guard: this step only makes sense in this stage.
        if await self._stage() != CURING:
            return

        log.info("sensor-grid %s sealant cured", self.id)
        await self._state_manager.set_state("stage", AWAITING_INSPECTION)
        await self._schedule_once("InspectionTimeout", INSPECTION_WAIT)

    async def pass_inspection(self) -> dict:
        # The guard again: an inspection means something only in this stage.
        if await self._stage() != AWAITING_INSPECTION:
            return {"ok": False, "reason": "NOT_AWAITING_INSPECTION"}

        # The inspection came in time, so the timeout reminder must never fire.
        await self.unregister_reminder("InspectionTimeout")
        log.info("sensor-grid %s inspection passed", self.id)
        await self._finish("RESTORED")
        return {"ok": True, "reason": None}

    # InspectionTimeout fires when nobody inspected in time.
    async def _inspection_timeout(self) -> None:
        if await self._stage() != AWAITING_INSPECTION:
            return

        await self._finish("ESCALATED")

    async def get_status(self) -> dict:
        _, sensor_id = await self._state_manager.try_get_state("sensorId")
        _, result = await self._state_manager.try_get_state("result")
        return {
            "repairId": self.id.id,
            "sensorId": sensor_id or "",
            "stage": await self._stage(),
            "result": result,
        }

    # The restore step runs either way, with the result of the repair. In this demo it only logs.
    async def _finish(self, result: str) -> None:
        _, sensor_id = await self._state_manager.try_get_state("sensorId")
        log.info("sensor-grid %s %s restored", self.id, sensor_id)
        await self._state_manager.set_state("stage", COMPLETED)
        await self._state_manager.set_state("result", result)

    async def _stage(self) -> str:
        _, stage = await self._state_manager.try_get_state("stage")
        return stage or NO_STAGE

    # A reminder that fires once. With no period, Dapr removes the reminder after its first
    # firing. (A period of timedelta(0) does the opposite: it fires non-stop.)
    async def _schedule_once(self, name: str, due: timedelta) -> None:
        await self.register_reminder(name, b"", due, period=None)
