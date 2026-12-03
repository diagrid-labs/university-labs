import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import grpc
from dapr.ext.workflow.aio import DaprWorkflowClient
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from workflow import diagnose_sensor_workflow, wfr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("engineering")
# The workflow SDK logs every step at INFO. Keep only its warnings, so the demo's lines stand out.
logging.getLogger("durabletask-worker").setLevel(logging.WARNING)
logging.getLogger("durabletask-client").setLevel(logging.WARNING)


# Fields are snake_case in Python and camelCase in JSON (run_id <-> runId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# Both fields are optional. A missing, null or empty runId becomes diag- plus 8 hex characters,
# and a missing sensorId becomes node-a1, in the endpoint.
class DiagnosticsRequest(CamelModel):
    run_id: str | None = None
    sensor_id: str | None = None


class DiagnosticsStarted(CamelModel):
    run_id: str


# The field order is the JSON key order.
class DiagnosticsStatus(CamelModel):
    run_id: str
    status: str
    output: Any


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


# A run that doesn't exist (404). Endpoints raise it, and one handler turns it into the error
# body, the same way as the gRPC handler above.
class DiagnosticsError(Exception):
    def __init__(self, code: str, status_code: int):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@app.exception_handler(DiagnosticsError)
async def diagnostics_error(_: Request, error: DiagnosticsError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status_code)


@app.post("/diagnostics", status_code=202, response_model=DiagnosticsStarted)
async def start_diagnostics(client: WorkflowClientDep, body: DiagnosticsRequest | None = None):
    run_id = (body and body.run_id) or f"diag-{uuid.uuid4().hex[:8]}"
    sensor_id = (body and body.sensor_id) or "node-a1"
    # The run ID becomes the workflow instance ID. The call returns as soon as the sidecar has
    # scheduled the workflow; the workflow itself runs in the background.
    await client.schedule_new_workflow(
        diagnose_sensor_workflow, input={"runId": run_id, "sensorId": sensor_id}, instance_id=run_id
    )
    return DiagnosticsStarted(run_id=run_id)


@app.get("/diagnostics/{run_id}", response_model=DiagnosticsStatus)
async def get_diagnostics(run_id: str, client: WorkflowClientDep) -> DiagnosticsStatus:
    # The sidecar reads the workflow's state from the state store.
    state = await client.get_workflow_state(run_id)
    if state is None:
        raise DiagnosticsError("DIAGNOSTICS_NOT_FOUND", 404)
    status = state.runtime_status.name
    # In-between statuses show as RUNNING, so the learner only sees five statuses.
    if status in ("PENDING", "CONTINUED_AS_NEW", "STALLED"):
        status = "RUNNING"
    output = json.loads(state.serialized_output) if state.serialized_output else None
    return DiagnosticsStatus(run_id=run_id, status=status, output=output)
