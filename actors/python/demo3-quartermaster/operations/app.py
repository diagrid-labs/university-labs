import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated, Any

from aiohttp import ClientError
from dapr.actor import ActorId, ActorProxy
from dapr.actor.runtime.config import ActorRuntimeConfig
from dapr.actor.runtime.runtime import ActorRuntime
from dapr.clients.exceptions import DaprInternalError
from dapr.ext.fastapi import DaprActor
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from pydantic.alias_generators import to_camel

from actors import MAX_COUNT, CargoHold, CargoHoldInterface, Quartermaster, QuartermasterInterface

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("operations")


# Fields are snake_case in Python and camelCase in JSON (hold_id <-> holdId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The body of POST /holds/{hold_id}/crates. StrictInt reads only JSON integers: "5" and 2.5
# are refused instead of converted. None means the count is missing.
class AddCratesRequest(CamelModel):
    count: StrictInt | None = None


# The field order is the JSON key order.
class HoldView(CamelModel):
    hold_id: str
    crates: int


# The response of POST /transfers: the new transfer count and both holds.
class TransferView(CamelModel):
    transfers: int
    from_: HoldView = Field(alias="from")
    to: HoldView


# The response of GET /quartermaster.
class QuartermasterView(CamelModel):
    transfers: int


# The input rules, the same in every language of the track. The endpoints check them before
# they call an actor. MAX_COUNT comes from actors.py, because the actors check the count too.
# Hold IDs are lowercase letters, digits and dashes, at most 32 characters. fullmatch ends the
# match at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,32}")


def valid_id(hold_id: str) -> bool:
    return ID_PATTERN.fullmatch(hold_id) is not None


# A count is a whole number from 1 to 1000. A missing count is None.
def valid_count(count: int | None) -> bool:
    return count is not None and 1 <= count <= MAX_COUNT


# A body counts only when it is sent as JSON (Content-Type: application/json), the same as in the
# other languages of the track. Any other body is treated as no body. A malformed JSON body
# raises ValueError.
async def json_body(request: Request) -> Any:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        return None
    return await request.json()


# There is one quartermaster on the ship, so its actor ID is fixed.
QUARTERMASTER_ID = "meridian"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # DaprActor adds the routes the sidecar calls (/dapr/config, /actors/...) to this FastAPI
    # app. Registering the types tells the sidecar that this app hosts CargoHold and Quartermaster
    # actors.
    actors = DaprActor(app)
    await actors.register_actor(CargoHold)
    await actors.register_actor(Quartermaster)
    # Dapr deactivates a hold that has had no calls for 15 seconds. Its state stays in the store.
    # When an actor moves to another app instance, Dapr waits up to 10 seconds for its running
    # call to finish before it moves it.
    ActorRuntime.set_actor_config(
        ActorRuntimeConfig(
            actor_idle_timeout=timedelta(seconds=15),
            drain_ongoing_call_timeout=timedelta(seconds=10),
            drain_rebalanced_actors=True,
        )
    )
    yield


app = FastAPI(lifespan=lifespan)


# There is no CargoHold() here. The proxy only names the actor type and the ID, and Dapr
# finds (or activates) that actor and sends it the call.
class Holds:
    def get(self, hold_id: str) -> CargoHoldInterface:
        return ActorProxy.create("CargoHold", ActorId(hold_id), CargoHoldInterface)


def get_holds() -> Holds:
    return Holds()


HoldsDep = Annotated[Holds, Depends(get_holds)]


def get_quartermaster() -> QuartermasterInterface:
    return ActorProxy.create("Quartermaster", ActorId(QUARTERMASTER_ID), QuartermasterInterface)


QuartermasterDep = Annotated[QuartermasterInterface, Depends(get_quartermaster)]


# One handler turns any failed actor call into the error body, so the endpoints only describe
# the happy path. An actor call that Dapr answers with an error (the actor raised, the actor
# type is unknown) raises DaprHttpError, a subclass of DaprInternalError. A sidecar that is down
# raises aiohttp's ClientError instead, handled below.
@app.exception_handler(DaprInternalError)
async def actor_call_failed(_: Request, error: DaprInternalError) -> JSONResponse:
    log.warning("operations actor call failed: %s", error.message)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


# With the sidecar down there is no Dapr answer at all: the proxy cannot connect, and aiohttp
# raises a ClientError (ClientConnectorError) instead of a DaprInternalError. It gets the same
# error body.
@app.exception_handler(ClientError)
async def sidecar_unreachable(_: Request, error: ClientError) -> JSONResponse:
    log.warning("operations actor call failed: %s", error)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


@app.post("/holds/{hold_id}/crates", response_model=HoldView, response_model_by_alias=True)
async def add_crates(hold_id: str, request: Request, holds: HoldsDep):
    if not valid_id(hold_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # The body is read by hand, not declared as a parameter: FastAPI would answer a bad body
    # with its own 422, and it would do that before the ID check. Any body that is not a JSON
    # object with an integer count (malformed, "5", 2.5, missing) ends up as "no count".
    try:
        count = AddCratesRequest.model_validate(await json_body(request)).count
    except (ValueError, ValidationError):
        count = None
    if count is None or not valid_count(count):
        return JSONResponse({"error": "INVALID_COUNT"}, status_code=400)

    crates = await holds.get(hold_id).add_crates(count)
    return HoldView(hold_id=hold_id, crates=crates)


@app.get("/holds/{hold_id}", response_model=HoldView, response_model_by_alias=True)
async def get_hold(hold_id: str, holds: HoldsDep):
    if not valid_id(hold_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # Calling a hold that was never loaded activates it, and it starts with 0 crates.
    return HoldView(hold_id=hold_id, crates=await holds.get(hold_id).get_crates())


@app.post("/transfers", response_model=TransferView, response_model_by_alias=True)
async def transfer(request: Request, quartermaster: QuartermasterDep):
    # The body is read by hand, so each field gets its own error and no 422 leaks. A body that
    # is not a JSON object has no fields at all and fails the first check: INVALID_ID.
    try:
        body = await json_body(request)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        body = {}
    from_id, to_id, count = body.get("from"), body.get("to"), body.get("count")

    # The checks run in this order, the same in every language: the from ID, the to ID, the
    # count, then from = to. The first one that fails is the error.
    valid_from = isinstance(from_id, str) and valid_id(from_id)
    valid_to = isinstance(to_id, str) and valid_id(to_id)
    if not (valid_from and valid_to):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)
    # bool is an int in Python, and true is not a count.
    if not isinstance(count, int) or isinstance(count, bool) or not valid_count(count):
        return JSONResponse({"error": "INVALID_COUNT"}, status_code=400)
    if from_id == to_id:
        return JSONResponse({"error": "SAME_HOLD"}, status_code=400)

    # The endpoint calls only the quartermaster. The quartermaster calls the holds itself.
    result: dict[str, Any] = await quartermaster.transfer({"from": from_id, "to": to_id, "count": count})
    if not result["ok"]:
        # A refusal is a return value, not an exception, so it is a 409 and not the 500 of the
        # error handler.
        return JSONResponse({"error": result["reason"]}, status_code=409)
    return TransferView(
        transfers=result["transfers"],
        from_=HoldView(hold_id=from_id, crates=result["fromCrates"]),
        to=HoldView(hold_id=to_id, crates=result["toCrates"]),
    )


@app.get("/quartermaster", response_model=QuartermasterView, response_model_by_alias=True)
async def get_quartermaster_view(quartermaster: QuartermasterDep):
    return QuartermasterView(transfers=await quartermaster.get_transfers())
