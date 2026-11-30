import logging

from dapr.actor import Actor, ActorId, ActorInterface, ActorProxy, actormethod
from pydantic import BaseModel, ConfigDict, Field, StrictInt

log = logging.getLogger("operations")

# The most crates one call may add, remove or transfer. app.py imports it for its own check.
MAX_COUNT = 1000

INSUFFICIENT_CRATES = "INSUFFICIENT_CRATES"


# The contract callers program against. Callers only need this interface, never the class that
# implements it: the proxy turns each call into a request to the sidecar. The name goes in
# @actormethod because the bare @actormethod() leaves the method out of the proxy's lookup
# (SDK 1.19.0); the name is the one callers use through the proxy.
class CargoHoldInterface(ActorInterface):
    @actormethod(name="add_crates")
    async def add_crates(self, count: int) -> int: ...

    @actormethod(name="get_crates")
    async def get_crates(self) -> int: ...

    # A refusal is a return value, not an exception: {"ok", "crates", "reason"}.
    @actormethod(name="remove_crates")
    async def remove_crates(self, count: int) -> dict: ...


# The quartermaster moves crates between holds. transfer takes ONE argument, because the Python
# proxy passes a single argument: a dict with "from", "to" and "count".
class QuartermasterInterface(ActorInterface):
    @actormethod(name="transfer")
    async def transfer(self, request: dict) -> dict: ...

    @actormethod(name="get_transfers")
    async def get_transfers(self) -> int: ...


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
        return total

    async def get_crates(self) -> int:
        return await self._crates()

    async def remove_crates(self, count: int) -> dict:
        # The same guard as add_crates: a bad count is a broken caller, so it raises.
        if not 1 <= count <= MAX_COUNT:
            raise ValueError(f"count must be from 1 to {MAX_COUNT}, got {count}")

        # The check and the write are in one turn, so no other call can take the crates between
        # them: the hold never goes below 0.
        crates = await self._crates()
        if crates < count:
            # Too few crates is a business answer, not a failure: return it and change nothing.
            return {"ok": False, "crates": crates, "reason": INSUFFICIENT_CRATES}

        left = crates - count
        # Saved when the method returns.
        await self._state_manager.set_state("crates", left)
        return {"ok": True, "crates": left, "reason": None}

    # Reads "crates" from the actor state store, or 0 for a hold that has never been loaded.
    async def _crates(self) -> int:
        found, crates = await self._state_manager.try_get_state("crates")
        return crates if found else 0


# What the endpoint sends the Quartermaster, validated on the actor side. "from" is a Python
# keyword, so the field is from_ with the alias "from".
class TransferRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    count: StrictInt


# There is one quartermaster on the ship (ID "meridian"). It is an actor too, so it calls the
# holds the same way the endpoints do: through a proxy.
class Quartermaster(Actor, QuartermasterInterface):
    async def transfer(self, request: dict) -> dict:
        req = TransferRequest.model_validate(request)

        # Actor-to-actor calls: proxies to two other actors. Each call goes through the sidecar,
        # which routes it to the hold's actor, and each hold runs it as one of its own turns.
        # This turn of the quartermaster waits meanwhile, so concurrent transfers run one at a
        # time.
        source = ActorProxy.create("CargoHold", ActorId(req.from_), CargoHoldInterface)
        target = ActorProxy.create("CargoHold", ActorId(req.to), CargoHoldInterface)

        # No calling back: the quartermaster calls the holds, and a hold never calls the
        # quartermaster. This turn is still running while the hold works, and without reentrancy
        # (which these demos don't use) a call back into the quartermaster would wait for this
        # turn to end, while this turn waits for the hold: a deadlock.
        removed = await source.remove_crates(req.count)
        transfers = await self._transfers()
        if not removed["ok"]:
            # The hold refused. Stop here: nothing was taken, so nothing is added and the
            # transfer isn't counted. The to hold wasn't called, so its count isn't known (0).
            log.info(
                "operations Quartermaster %s refused %d crates from %s: %s",
                self.id, req.count, req.from_, removed["reason"],
            )
            return {
                "ok": False, "reason": removed["reason"], "transfers": transfers,
                "fromCrates": removed["crates"], "toCrates": 0,
            }

        # No transactions across actors. Each hold is consistent with itself, not with the other
        # hold. If this add_crates failed after remove_crates succeeded, the crates would be
        # gone: nothing rolls back the remove. A process that needs to undo earlier steps
        # (compensation) belongs in Dapr Workflow, not in a chain of actor calls.
        to_crates = await target.add_crates(req.count)

        # Counted in the quartermaster's own state, saved when this method returns.
        transfers += 1
        await self._state_manager.set_state("transfers", transfers)

        log.info(
            "operations Quartermaster %s moved %d crates from %s to %s",
            self.id, req.count, req.from_, req.to,
        )
        return {
            "ok": True, "reason": None, "transfers": transfers,
            "fromCrates": removed["crates"], "toCrates": to_crates,
        }

    async def get_transfers(self) -> int:
        return await self._transfers()

    async def _transfers(self) -> int:
        found, transfers = await self._state_manager.try_get_state("transfers")
        return transfers if found else 0
