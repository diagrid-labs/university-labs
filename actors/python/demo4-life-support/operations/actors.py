import logging
from datetime import timedelta
from typing import Any

from dapr.actor import Actor, ActorInterface, Remindable, actormethod

log = logging.getLogger("operations")


# The contract callers program against. The name goes in @actormethod because the bare
# @actormethod() leaves the method out of the proxy's lookup (SDK 1.19.0).
class LifeSupportInterface(ActorInterface):
    @actormethod(name="start")
    async def start(self) -> None: ...

    @actormethod(name="stop")
    async def stop(self) -> None: ...

    @actormethod(name="get_status")
    async def get_status(self) -> dict[str, int]: ...


# Keeps the air breathable on one deck. It runs two kinds of scheduled work:
#
# - AirCheck is a timer. A timer lives in the memory of the active actor. It is gone when the
#   actor is deactivated or the app stops, and nothing brings it back.
# - ScrubberCycle is a reminder. A reminder is a job in the Dapr Scheduler, the same service that
#   runs the Jobs API and Dapr Workflow. It outlives the app: after a restart the Scheduler fires
#   it again, and Dapr activates the actor to receive it.
#
# Use a timer for work that only matters while the actor is active. Use a reminder for work that
# must happen even if the app restarts.
class LifeSupport(Actor, LifeSupportInterface, Remindable):
    async def start(self) -> None:
        # The timer: first fires after 5 seconds, then every 5 seconds. Dapr calls air_check.
        # The sidecar keeps the timer for this activation only. Each firing counts as activity,
        # so the actor isn't deactivated while the timer runs. Registering a timer with the same
        # name again replaces it.
        await self.register_timer(
            "AirCheck", self.air_check, None, timedelta(seconds=5), timedelta(seconds=5)
        )

        # The reminder: first fires after 10 seconds, then every 10 seconds. It is stored as a
        # job in the Scheduler (dapr scheduler list shows actor/LifeSupport/deck-7/ScrubberCycle).
        # Dapr calls receive_reminder with the reminder's name. Registering a reminder with the
        # same name again replaces it.
        await self.register_reminder(
            "ScrubberCycle", b"", timedelta(seconds=10), timedelta(seconds=10)
        )

    async def stop(self) -> None:
        # Unregisters both. Without this, the reminder would keep firing, even across restarts.
        await self.unregister_timer("AirCheck")
        await self.unregister_reminder("ScrubberCycle")

    async def get_status(self) -> dict[str, int]:
        return {
            "airChecks": await self._counter("airChecks"),
            "scrubberCycles": await self._counter("scrubberCycles"),
        }

    # The timer callback. It is a turn like any other call: no other call to this deck runs at
    # the same time. Timer callbacks receive the state passed to register_timer (None here).
    async def air_check(self, _state: Any) -> None:
        count = await self._counter("airChecks") + 1
        # The SDK saves the state when the turn ends, so there is no save_state call here.
        await self._state_manager.set_state("airChecks", count)
        log.info("operations LifeSupport %s air check %d (timer)", self.id, count)

    # Dapr calls this for every reminder of this actor, so it checks which one fired.
    async def receive_reminder(
        self,
        name: str,
        state: bytes,
        due_time: timedelta,
        period: timedelta,
        ttl: timedelta | None = None,
    ) -> None:
        if name == "ScrubberCycle":
            await self._scrubber_cycle()

    async def _scrubber_cycle(self) -> None:
        count = await self._counter("scrubberCycles") + 1
        await self._state_manager.set_state("scrubberCycles", count)
        log.info("operations LifeSupport %s scrubber cycle %d (reminder)", self.id, count)

    # Reads a counter from the actor state store, or 0 if it was never written.
    async def _counter(self, key: str) -> int:
        found, value = await self._state_manager.try_get_state(key)
        return value if found else 0
