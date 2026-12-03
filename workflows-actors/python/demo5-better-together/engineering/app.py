import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import grpc
from dapr.ext.workflow import WorkflowState
from dapr.ext.workflow.aio import DaprWorkflowClient
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError
from pydantic.alias_generators import to_camel

from workflow import hull_repair_workflow, wfr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("engineering")
# The workflow SDK logs every step at INFO. Keep only its warnings, so the demo's lines stand out.
logging.getLogger("durabletask-worker").setLevel(logging.WARNING)
logging.getLogger("durabletask-client").setLevel(logging.WARNING)


# Fields are snake_case in Python and camelCase in JSON (repair_id <-> repairId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The body of POST /repairs. StrictStr reads only JSON strings. None means the field is missing.
class RepairRequest(CamelModel):
    repair_id: StrictStr | None = None
    sensor_id: StrictStr | None = None


class RepairStarted(CamelModel):
    repair_id: str


# The field order is the JSON key order.
class RepairStatus(CamelModel):
    repair_id: str
    status: str
    custom_status: str | None
    output: Any


# IDs are lowercase letters, digits and dashes, at most 40 characters. fullmatch ends the match
# at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")


def valid_id(value: str | None) -> bool:
    return value is not None and ID_PATTERN.fullmatch(value) is not None


# A body counts only when it is sent as JSON (Content-Type: application/json), the same as in the
# other languages of the track. Any other body, or one that can't be read, ends up as no IDs, so
# the endpoint answers INVALID_ID instead of FastAPI's own 422.
async def read_request(request: Request) -> RepairRequest:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        return RepairRequest()
    try:
        return RepairRequest.model_validate(await request.json())
    except (ValueError, ValidationError):
        return RepairRequest()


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


# A repair that doesn't exist (404), an ID that is refused (400), an ID that is already running
# (409) or an inspection that is not wanted (409). Endpoints raise it, and one handler turns it into the error body, the same way
# as the gRPC handler above.
class RepairError(Exception):
    def __init__(self, code: str, status_code: int):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@app.exception_handler(RepairError)
async def repair_error(_: Request, error: RepairError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status_code)


@app.post("/repairs", status_code=202, response_model=RepairStarted, response_model_by_alias=True)
async def start_repair(client: WorkflowClientDep, request: Request):
    body = await read_request(request)
    if not valid_id(body.repair_id) or not valid_id(body.sensor_id):
        raise RepairError("INVALID_ID", 400)

    # The repair ID becomes the workflow instance ID. The call returns as soon as the sidecar
    # has scheduled the workflow; the workflow itself runs in the background.
    # A repair ID that is still running comes back as the gRPC status ALREADY_EXISTS. sensor-grid
    # starts repairs this way and counts the 409 as "started", so it gets its own answer instead
    # of the generic workflow error. Any other gRPC error still reaches that handler.
    try:
        await client.schedule_new_workflow(
            hull_repair_workflow,
            input={"repairId": body.repair_id, "sensorId": body.sensor_id},
            instance_id=body.repair_id,
        )
    except grpc.RpcError as error:
        if error.code() == grpc.StatusCode.ALREADY_EXISTS:
            raise RepairError("REPAIR_ALREADY_EXISTS", 409) from error
        raise
    return RepairStarted(repair_id=body.repair_id)


def status_of(state: WorkflowState) -> str:
    # In-between statuses show as RUNNING, so the learner only sees five statuses.
    status = state.runtime_status.name
    return "RUNNING" if status in ("PENDING", "CONTINUED_AS_NEW", "STALLED") else status


@app.get("/repairs/{repair_id}", response_model=RepairStatus, response_model_by_alias=True)
async def get_repair(repair_id: str, client: WorkflowClientDep) -> RepairStatus:
    if not valid_id(repair_id):
        raise RepairError("INVALID_ID", 400)

    # The sidecar reads the workflow's state from the state store.
    state = await client.get_workflow_state(repair_id)
    if state is None:
        raise RepairError("REPAIR_NOT_FOUND", 404)
    status = status_of(state)
    # A string custom status is stored as it is, not as JSON. It is None until the workflow's
    # first line has run.
    custom_status = state.serialized_custom_status or None
    output = json.loads(state.serialized_output) if state.serialized_output else None
    return RepairStatus(repair_id=repair_id, status=status, custom_status=custom_status, output=output)


@app.post("/repairs/{repair_id}/inspection", status_code=202, response_model=RepairStarted, response_model_by_alias=True)
async def pass_inspection(repair_id: str, client: WorkflowClientDep):
    if not valid_id(repair_id):
        raise RepairError("INVALID_ID", 400)

    state = await client.get_workflow_state(repair_id)
    if state is None:
        raise RepairError("REPAIR_NOT_FOUND", 404)
    # An inspection only means something to a repair that is still running.
    if status_of(state) != "RUNNING":
        raise RepairError("NOT_AWAITING_INSPECTION", 409)

    # Raising an event sends it to the workflow instance. If the workflow isn't waiting for it
    # yet (it is still curing), Dapr keeps the event until the workflow asks for it.
    await client.raise_workflow_event(repair_id, "InspectionPassed")
    return RepairStarted(repair_id=repair_id)
