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
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError
from pydantic.alias_generators import to_camel

from actors import NO_STAGE, HullRepair, HullRepairInterface

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sensor-grid")


# Fields are snake_case in Python and camelCase in JSON (repair_id <-> repairId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The body of POST /actor-repairs. StrictStr reads only JSON strings. None means the field is
# missing.
class RepairRequest(CamelModel):
    repair_id: StrictStr | None = None
    sensor_id: StrictStr | None = None


class RepairStarted(CamelModel):
    repair_id: str


# The field order is the JSON key order.
class RepairView(CamelModel):
    repair_id: str
    sensor_id: str
    stage: str
    result: str | None


# IDs are lowercase letters, digits and dashes, at most 40 characters. fullmatch ends the match
# at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")


def valid_id(value: str | None) -> bool:
    return value is not None and ID_PATTERN.fullmatch(value) is not None


# A body counts only when it is sent as JSON (Content-Type: application/json), the same as in the
# other languages of the track. Any other body is treated as no body. A malformed JSON body
# raises ValueError.
async def json_body(request: Request) -> Any:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        return None
    return await request.json()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # DaprActor adds the routes the sidecar calls (/dapr/config, /actors/...) to this FastAPI
    # app. Registering the type tells the sidecar that this app hosts HullRepair actors.
    actors = DaprActor(app)
    await actors.register_actor(HullRepair)
    # Dapr deactivates a repair that has had no calls for 15 seconds. Its state and its reminders
    # stay in the store and the Scheduler, and a firing reminder activates it again. When an
    # actor moves to another app instance, Dapr waits up to 10 seconds for its running call to
    # finish before it moves it.
    ActorRuntime.set_actor_config(
        ActorRuntimeConfig(
            actor_idle_timeout=timedelta(seconds=15),
            drain_ongoing_call_timeout=timedelta(seconds=10),
            drain_rebalanced_actors=True,
        )
    )
    yield


app = FastAPI(lifespan=lifespan)


# There is no HullRepair() here. The proxy only names the actor type and the ID, and Dapr
# finds (or activates) that actor and sends it the call.
class Repairs:
    def get(self, repair_id: str) -> HullRepairInterface:
        return ActorProxy.create("HullRepair", ActorId(repair_id), HullRepairInterface)


def get_repairs() -> Repairs:
    return Repairs()


RepairsDep = Annotated[Repairs, Depends(get_repairs)]


# One handler turns any failed actor call into the error body, so the endpoints only describe
# the happy path. An actor call that Dapr answers with an error (the actor raised, the actor
# type is unknown) raises DaprHttpError, a subclass of DaprInternalError.
@app.exception_handler(DaprInternalError)
async def actor_call_failed(_: Request, error: DaprInternalError) -> JSONResponse:
    log.warning("sensor-grid actor call failed: %s", error.message)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


# With the sidecar down there is no Dapr answer at all: the proxy cannot connect, and aiohttp
# raises a ClientError instead of a DaprInternalError. It gets the same error body.
@app.exception_handler(ClientError)
async def sidecar_unreachable(_: Request, error: ClientError) -> JSONResponse:
    log.warning("sensor-grid actor call failed: %s", error)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


# The call answers after about 2 seconds: the drone and the patch run inside the actor's start.
# The cure and the wait for the inspection then run on reminders, in the background.
@app.post("/actor-repairs", status_code=202, response_model=RepairStarted, response_model_by_alias=True)
async def start_repair(request: Request, repairs: RepairsDep):
    # The body is read by hand, not declared as a parameter: FastAPI would answer a bad body with
    # its own 422. Any body that is not a JSON object with two string IDs ends up as no IDs.
    try:
        body = RepairRequest.model_validate(await json_body(request))
    except (ValueError, ValidationError):
        body = RepairRequest()
    if not valid_id(body.repair_id) or not valid_id(body.sensor_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    await repairs.get(body.repair_id).start(body.sensor_id)
    return RepairStarted(repair_id=body.repair_id)


@app.get("/actor-repairs/{repair_id}", response_model=RepairView, response_model_by_alias=True)
async def get_repair(repair_id: str, repairs: RepairsDep):
    if not valid_id(repair_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    view = await repairs.get(repair_id).get_status()
    # A repair that was never started has no stage.
    if view["stage"] == NO_STAGE:
        return JSONResponse({"error": "REPAIR_NOT_FOUND"}, status_code=404)
    return RepairView.model_validate(view)


@app.post("/actor-repairs/{repair_id}/inspection", status_code=202, response_model=RepairStarted, response_model_by_alias=True)
async def pass_inspection(repair_id: str, repairs: RepairsDep):
    if not valid_id(repair_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # The actor decides: a business refusal is a return value, not an error.
    inspection = await repairs.get(repair_id).pass_inspection()
    if not inspection["ok"]:
        return JSONResponse({"error": inspection["reason"]}, status_code=409)
    return RepairStarted(repair_id=repair_id)
