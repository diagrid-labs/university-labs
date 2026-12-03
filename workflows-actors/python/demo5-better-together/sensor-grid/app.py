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
from pydantic import BaseModel, ConfigDict, StrictFloat, ValidationError
from pydantic.alias_generators import to_camel

from actors import HullSensor, HullSensorInterface, valid_reading

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sensor-grid")


# Fields are snake_case in Python and camelCase in JSON (hull_temp_c <-> hullTempC).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The body of POST /sensors/{sensor_id}/readings. StrictFloat reads only JSON numbers: "95" is
# refused instead of converted. None means the reading is missing.
class ReadingRequest(CamelModel):
    hull_temp_c: StrictFloat | None = None


# The field order is the JSON key order.
class SensorView(CamelModel):
    sensor_id: str
    last_reading: float | None
    readings: int
    mode: str
    repairs: int
    # Only a reading that started a repair has a repair ID. The endpoints leave the field out
    # (response_model_exclude_unset) when the actor did not send it.
    repair_id: str | None = None


# Sensor IDs are lowercase letters, digits and dashes, at most 40 characters. fullmatch ends the
# match at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")


def valid_id(sensor_id: str) -> bool:
    return ID_PATTERN.fullmatch(sensor_id) is not None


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
    # app. Registering the type tells the sidecar that this app hosts HullSensor actors.
    actors = DaprActor(app)
    await actors.register_actor(HullSensor)
    # Dapr deactivates a sensor that has had no calls for 15 seconds. Its state stays in the
    # store. When an actor moves to another app instance, Dapr waits up to 10 seconds for its
    # running call to finish before it moves it.
    ActorRuntime.set_actor_config(
        ActorRuntimeConfig(
            actor_idle_timeout=timedelta(seconds=15),
            drain_ongoing_call_timeout=timedelta(seconds=10),
            drain_rebalanced_actors=True,
        )
    )
    yield


app = FastAPI(lifespan=lifespan)


# There is no HullSensor() here. The proxy only names the actor type and the ID, and Dapr
# finds (or activates) that actor and sends it the call.
class Sensors:
    def get(self, sensor_id: str) -> HullSensorInterface:
        return ActorProxy.create("HullSensor", ActorId(sensor_id), HullSensorInterface)


def get_sensors() -> Sensors:
    return Sensors()


SensorsDep = Annotated[Sensors, Depends(get_sensors)]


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


@app.post("/sensors/{sensor_id}/readings", response_model=SensorView, response_model_by_alias=True, response_model_exclude_unset=True)
async def record_reading(sensor_id: str, request: Request, sensors: SensorsDep):
    if not valid_id(sensor_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # The body is read by hand, not declared as a parameter: FastAPI would answer a bad body
    # with its own 422 (and before the ID check). The strictness comes from StrictFloat. Any
    # body that is not a JSON object with a numeric hullTempC (malformed, "95", missing) ends up
    # as "no reading".
    try:
        hull_temp_c = ReadingRequest.model_validate(await json_body(request)).hull_temp_c
    except (ValueError, ValidationError):
        hull_temp_c = None
    if not valid_reading(hull_temp_c):
        return JSONResponse({"error": "INVALID_READING"}, status_code=400)

    view = await sensors.get(sensor_id).record_reading(hull_temp_c)
    return SensorView.model_validate(view)


@app.get("/sensors/{sensor_id}", response_model=SensorView, response_model_by_alias=True, response_model_exclude_unset=True)
async def get_sensor(sensor_id: str, sensors: SensorsDep):
    if not valid_id(sensor_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # Calling a sensor that was never loaded activates it, and it has no reading yet.
    return SensorView.model_validate(await sensors.get(sensor_id).get_status())
