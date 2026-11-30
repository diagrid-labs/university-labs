import logging

from dapr.actor import Actor, ActorInterface, actormethod

log = logging.getLogger("operations")

# The most crates one call may add, remove or transfer. app.py imports it for its own check.
MAX_COUNT = 1000


# The contract callers program against. Callers only need this interface, never the class that
# implements it: the proxy turns each call into a request to the sidecar. The name goes in
# @actormethod because the bare @actormethod() leaves the method out of the proxy's lookup
# (SDK 1.19.0); the name is the one callers use through the proxy.
class CargoHoldInterface(ActorInterface):
    @actormethod(name="add_crates")
    async def add_crates(self, count: int) -> int: ...

    @actormethod(name="get_crates")
    async def get_crates(self) -> int: ...

    @actormethod(name="empty_hold")
    async def empty_hold(self) -> None: ...


# One CargoHold actor exists per hold ID: hold-a and hold-b are two actors, each with its own
# state. Nothing in the app creates them. Dapr activates an actor the first time it is called,
# and runs at most one call per actor at a time (a "turn"). The class name is the actor type.
class CargoHold(Actor, CargoHoldInterface):
    # Runs when Dapr activates this hold: on its first call, or on the first call after it was
    # deactivated.
    async def _on_activate(self) -> None:
        log.info("operations CargoHold %s activated", self.id)

    # Runs when Dapr deactivates this hold after it has been idle for the idle timeout (15s, set
    # in app.py). The state stays in the actor state store, so nothing is lost.
    async def _on_deactivate(self) -> None:
        log.info("operations CargoHold %s deactivated", self.id)

    async def add_crates(self, count: int) -> int:
        # The app validates the count, but the actor checks it too (from 1 to 1000): anyone can
        # call an actor straight through the sidecar.
        if not 1 <= count <= MAX_COUNT:
            raise ValueError(f"count must be from 1 to {MAX_COUNT}, got {count}")

        # No other call to this hold can run between this read and the write: that is the turn.
        total = await self._crates() + count
        # The SDK saves the state when the method returns, so there is no save_state call here.
        await self._state_manager.set_state("crates", total)

        # No "loaded N crates" log line in this demo: a frenzy makes 100 calls and the line
        # would bury everything else in the terminal.
        return total

    async def get_crates(self) -> int:
        return await self._crates()

    # Sets the hold back to 0 crates. The frenzy calls this first so every run starts at 0.
    async def empty_hold(self) -> None:
        await self._state_manager.set_state("crates", 0)

    # Reads "crates" from the actor state store, or 0 for a hold that has never been loaded.
    async def _crates(self) -> int:
        found, crates = await self._state_manager.try_get_state("crates")
        return crates if found else 0
