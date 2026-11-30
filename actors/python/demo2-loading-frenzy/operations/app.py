import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated, Any, Literal

from aiohttp import ClientError
from dapr.actor import ActorId, ActorProxy
from dapr.actor.runtime.config import ActorRuntimeConfig
from dapr.actor.runtime.runtime import ActorRuntime
from dapr.aio.clients import DaprClient
from dapr.clients.exceptions import DaprInternalError
from dapr.ext.fastapi import DaprActor
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from grpc import RpcError
from pydantic import BaseModel, ConfigDict, StrictInt, ValidationError
from pydantic.alias_generators import to_camel

from actors import MAX_COUNT, CargoHold, CargoHoldInterface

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


# The field order is the JSON key order.
class FrenzyResult(CamelModel):
    mode: Literal["actor", "direct"]
    expected: int
    actual: int
    duration_ms: int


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


FRENZY_CALLS = 100
STATE_STORE = "statestore"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # DaprActor adds the routes the sidecar calls (/dapr/config, /actors/...) to this FastAPI
    # app. Registering the type tells the sidecar that this app hosts CargoHold actors.
    actors = DaprActor(app)
    await actors.register_actor(CargoHold)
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
    # The direct path of the frenzy talks to the State API with this client, with no actor
    # involved. One client for the whole app, closed when the app stops.
    async with DaprClient() as client:
        app.state.dapr_client = client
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


def get_dapr_client(request: Request) -> DaprClient:
    return request.app.state.dapr_client


DaprClientDep = Annotated[DaprClient, Depends(get_dapr_client)]


# One handler turns any failed actor call into the error body, so the endpoints only describe
# the happy path. An actor call that Dapr answers with an error (the actor raised, the actor
# type is unknown) raises DaprHttpError, a subclass of DaprInternalError. A sidecar that is down
# raises aiohttp's ClientError instead, handled below. A failed save_state in the direct frenzy
# raises DaprInternalError too, so it lands here as well.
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


# A failed get_state in the direct frenzy raises DaprGrpcError instead, which is a
# grpc.RpcError.
@app.exception_handler(RpcError)
async def state_call_failed(_: Request, error: RpcError) -> JSONResponse:
    log.warning("operations actor call failed: %s", error.details())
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


@app.post("/holds/{hold_id}/frenzy", response_model=FrenzyResult, response_model_by_alias=True)
async def frenzy(hold_id: str, holds: HoldsDep, dapr: DaprClientDep, mode: str | None = None):
    if not valid_id(hold_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)
    # mode is read as a plain string so a wrong value gets our 400, not FastAPI's 422.
    if mode not in ("actor", "direct"):
        return JSONResponse({"error": "INVALID_MODE"}, status_code=400)

    if mode == "actor":
        # The lesson: Dapr queues the calls per actor ID and runs them one at a time, so each
        # add_crates reads and writes without another call in between. All 100 land. The price
        # is in duration_ms: a single busy actor ID is a bottleneck.
        hold = holds.get(hold_id)
        await hold.empty_hold()

        started = time.perf_counter()
        await asyncio.gather(*(hold.add_crates(1) for _ in range(FRENZY_CALLS)))
        elapsed = time.perf_counter() - started

        actual = await hold.get_crates()
    else:
        # The same read-modify-write, straight against the State API: no actor, no ETag.
        key = f"frenzy-{hold_id}"
        await dapr.save_state(STATE_STORE, key, "0")

        async def load_one_crate() -> None:
            value = int((await dapr.get_state(STATE_STORE, key)).data)
            # Stands in for the real work a handler does between its read and its write (a price
            # lookup, a validation call). Every task reads before any task writes, so the writes
            # overwrite each other and the count ends far below 100.
            await asyncio.sleep(0.02)
            await dapr.save_state(STATE_STORE, key, str(value + 1))

        started = time.perf_counter()
        await asyncio.gather(*(load_one_crate() for _ in range(FRENZY_CALLS)))
        elapsed = time.perf_counter() - started

        actual = int((await dapr.get_state(STATE_STORE, key)).data)

    duration_ms = round(elapsed * 1000)
    log.info(
        "operations frenzy %s mode=%s expected=%d actual=%d durationMs=%d",
        hold_id, mode, FRENZY_CALLS, actual, duration_ms,
    )
    return FrenzyResult(mode=mode, expected=FRENZY_CALLS, actual=actual, duration_ms=duration_ms)
