import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import grpc
from aiohttp import ClientError
from dapr.clients.exceptions import DaprInternalError
from dapr.ext.workflow import WorkflowStatus
from dapr.ext.workflow.aio import DaprWorkflowClient
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from sensor_grid import hull_sensor
from workflow import record_reading_workflow, wfr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("engineering")
# The workflow SDK logs every step at INFO. Keep only its warnings, so the demo's lines stand out.
logging.getLogger("durabletask-worker").setLevel(logging.WARNING)
logging.getLogger("durabletask-client").setLevel(logging.WARNING)


# Fields are snake_case in Python and camelCase in JSON (duration_ms <-> durationMs).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The answer of POST /sensors/{sensor_id}/burst. Mode is "actor" or "workflow". The field order
# is the JSON key order.
class BurstResult(CamelModel):
    mode: str
    readings: int
    duration_ms: int


# How many readings a burst sends.
BURST_READINGS = 100

# Sensor IDs are lowercase letters, digits and dashes, at most 40 characters. fullmatch ends the
# match at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # The runtime opens a gRPC stream to the sidecar and runs the workflow and activity code
    # the sidecar sends it. The client starts and inspects workflows.
    wfr.start()
    app.state.workflow_client = DaprWorkflowClient()
    yield
    wfr.shutdown()


app = FastAPI(lifespan=lifespan)


def get_workflow_client(request: Request) -> DaprWorkflowClient:
    return request.app.state.workflow_client


WorkflowClientDep = Annotated[DaprWorkflowClient, Depends(get_workflow_client)]


# A failed workflow call surfaces as a gRPC error. One handler turns it into the same 500 for
# every endpoint, so the endpoints only describe the happy path.
@app.exception_handler(grpc.RpcError)
async def workflow_failed(_: Request, error: grpc.RpcError) -> JSONResponse:
    # The client raises grpc.aio.AioRpcError; details() is its one-line message.
    logger.warning("engineering workflow call failed: %s", error.details())
    return JSONResponse({"error": "WORKFLOW_ERROR"}, status_code=500)


# A failed actor call (mode=actor) gets the same body: the burst is one call to the learner.
@app.exception_handler(DaprInternalError)
async def actor_call_failed(_: Request, error: DaprInternalError) -> JSONResponse:
    logger.warning("engineering workflow call failed: %s", error.message)
    return JSONResponse({"error": "WORKFLOW_ERROR"}, status_code=500)


# With the sidecar down the actor proxy raises aiohttp's ClientError instead.
@app.exception_handler(ClientError)
async def sidecar_unreachable(_: Request, error: ClientError) -> JSONResponse:
    logger.warning("engineering workflow call failed: %s", error)
    return JSONResponse({"error": "WORKFLOW_ERROR"}, status_code=500)


# A workflow that did not end COMPLETED.
class WorkflowEndedError(Exception):
    pass


@app.exception_handler(WorkflowEndedError)
async def workflow_ended(_: Request, error: WorkflowEndedError) -> JSONResponse:
    logger.warning("engineering workflow call failed: %s", error)
    return JSONResponse({"error": "WORKFLOW_ERROR"}, status_code=500)


# mode is read from the query by hand, not declared as a parameter: FastAPI would answer a
# missing mode with its own 422 (and before the ID check).
@app.post("/sensors/{sensor_id}/burst", response_model=BurstResult)
async def burst(sensor_id: str, request: Request, client: WorkflowClientDep):
    if ID_PATTERN.fullmatch(sensor_id) is None:
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)
    mode = request.query_params.get("mode")
    if mode not in ("actor", "workflow"):
        return JSONResponse({"error": "INVALID_MODE"}, status_code=400)

    # One ID per burst, so every workflow of a burst is new and a second burst doesn't collide
    # with the first (finished workflows stay in the state store until they are purged).
    burst_id = uuid.uuid4().hex[:8]

    # The readings go one after the other, each one finished before the next starts. That
    # measures the cost of one update, not concurrency: sending them at the same time is a
    # different question (see the dapr-actors track).
    started = time.perf_counter()
    for i in range(1, BURST_READINGS + 1):
        # Reading i counts from 1: 40.5, 41.0, 41.5, 42.0, 40.0, ... The 100th reading is 40.0.
        hull_temp_c = 40 + (i % 5) * 0.5

        if mode == "actor":
            # One actor call. The actor saves its state and answers.
            await hull_sensor(sensor_id).record_reading(hull_temp_c)
        else:
            # One workflow per reading. Scheduling returns at once, so the endpoint waits for
            # the workflow to complete before it sends the next reading. Each workflow keeps its
            # own history in the state store until it is purged.
            instance_id = f"reading-{burst_id}-{i}"
            await client.schedule_new_workflow(
                record_reading_workflow,
                input={"sensorId": sensor_id, "hullTempC": hull_temp_c},
                instance_id=instance_id,
            )
            state = await client.wait_for_workflow_completion(instance_id)
            if state is None or state.runtime_status != WorkflowStatus.COMPLETED:
                status = "unknown" if state is None else state.runtime_status.name
                raise WorkflowEndedError(f"workflow {instance_id} ended as {status}")
    duration_ms = int((time.perf_counter() - started) * 1000)

    # The duration is shown, not compared: the demo is about what each way writes and keeps.
    logger.info(
        "engineering burst %s mode=%s readings=%d durationMs=%d",
        sensor_id, mode, BURST_READINGS, duration_ms,
    )
    return BurstResult(mode=mode, readings=BURST_READINGS, duration_ms=duration_ms)
