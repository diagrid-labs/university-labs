import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import grpc
from dapr.ext.workflow.aio import DaprWorkflowClient
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError
from pydantic.alias_generators import to_camel

from workflow import firmware_rollout_workflow, wfr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("engineering")
# The workflow SDK logs every step at INFO. Keep only its warnings, so the demo's lines stand out.
logging.getLogger("durabletask-worker").setLevel(logging.WARNING)
logging.getLogger("durabletask-client").setLevel(logging.WARNING)


# Fields are snake_case in Python and camelCase in JSON (rollout_id <-> rolloutId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# Both fields are optional. A missing, null or empty rolloutId becomes rollout- plus 8 hex
# characters, and a missing or null version becomes 2.4, in the endpoint. StrictStr reads only
# JSON strings: 2.4 as a number is refused instead of converted.
class RolloutRequest(CamelModel):
    rollout_id: str | None = None
    version: StrictStr | None = None


class RolloutStarted(CamelModel):
    rollout_id: str


# The field order is the JSON key order.
class RolloutStatus(CamelModel):
    rollout_id: str
    status: str
    output: Any


# The three nodes of the hub, fixed like in sensor-grid.
SENSORS = ["node-a1", "node-a2", "node-a3"]

# A rollout without a version installs 2.4.
DEFAULT_VERSION = "2.4"

# Rollout IDs are lowercase letters, digits and dashes, at most 40 characters. fullmatch ends the
# match at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")

# A firmware version is two numbers with a dot, such as 2.4. [0-9], because \d also matches
# digits of other scripts.
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+")


# A body counts only when it is sent as JSON (Content-Type: application/json), the same as in the
# other languages of the track. Any other body is treated as no body. A body that can't be read
# (broken JSON, a version that is not a string) gets an empty version, so the endpoint answers
# INVALID_VERSION instead of FastAPI's own 422.
async def read_request(request: Request) -> RolloutRequest:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        return RolloutRequest()
    try:
        body = await request.json()
        return RolloutRequest() if body is None else RolloutRequest.model_validate(body)
    except (ValueError, ValidationError):
        return RolloutRequest(version="")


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


# A rollout that doesn't exist (404) or a request that is refused (400). Endpoints raise it, and
# one handler turns it into the error body, the same way as the gRPC handler above.
class RolloutError(Exception):
    def __init__(self, code: str, status_code: int):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@app.exception_handler(RolloutError)
async def rollout_error(_: Request, error: RolloutError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status_code)


@app.post("/rollouts", status_code=202, response_model=RolloutStarted)
async def start_rollout(client: WorkflowClientDep, request: Request):
    body = await read_request(request)
    rollout_id = body.rollout_id or f"rollout-{uuid.uuid4().hex[:8]}"
    if ID_PATTERN.fullmatch(rollout_id) is None:
        raise RolloutError("INVALID_ID", 400)
    version = DEFAULT_VERSION if body.version is None else body.version
    if VERSION_PATTERN.fullmatch(version) is None:
        raise RolloutError("INVALID_VERSION", 400)

    # The rollout ID becomes the workflow instance ID. The call returns as soon as the sidecar
    # has scheduled the workflow; the workflow itself runs in the background.
    await client.schedule_new_workflow(
        firmware_rollout_workflow,
        input={"rolloutId": rollout_id, "version": version, "sensors": SENSORS},
        instance_id=rollout_id,
    )
    return RolloutStarted(rollout_id=rollout_id)


@app.get("/rollouts/{rollout_id}", response_model=RolloutStatus)
async def get_rollout(rollout_id: str, client: WorkflowClientDep) -> RolloutStatus:
    if ID_PATTERN.fullmatch(rollout_id) is None:
        raise RolloutError("INVALID_ID", 400)
    # The sidecar reads the workflow's state from the state store.
    state = await client.get_workflow_state(rollout_id)
    if state is None:
        raise RolloutError("ROLLOUT_NOT_FOUND", 404)
    status = state.runtime_status.name
    # In-between statuses show as RUNNING, so the learner only sees five statuses.
    if status in ("PENDING", "CONTINUED_AS_NEW", "STALLED"):
        status = "RUNNING"
    output = json.loads(state.serialized_output) if state.serialized_output else None
    return RolloutStatus(rollout_id=rollout_id, status=status, output=output)
