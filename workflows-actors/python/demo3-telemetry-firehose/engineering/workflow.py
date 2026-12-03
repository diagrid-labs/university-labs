import json

import dapr.ext.workflow as wf
from dapr.aio.clients import DaprClient

# The workflow runtime hosts the workflows and activities registered below. app.py starts it.
wfr = wf.WorkflowRuntime()


# One workflow per reading, with a single step. Every yield is a checkpoint, and every workflow
# keeps its history in the state store until it is purged: its metadata, its custom status and six
# history events, 8 keys per reading. That is what the burst in app.py piles up. Because Dapr
# replays this function from the top, it must be deterministic.
@wfr.workflow(name="RecordReadingWorkflow")
def record_reading_workflow(ctx: wf.DaprWorkflowContext, reading: dict):
    yield ctx.call_activity(store_reading_activity, input=reading)
    return None


# The activity saves the reading with the State API: one value, written and not read back.
# Dapr runs an activity at least once, and saving the same value twice changes nothing.
@wfr.activity(name="StoreReadingActivity")
async def store_reading_activity(ctx: wf.WorkflowActivityContext, reading: dict) -> None:
    async with DaprClient() as client:
        # "statestore" is the component name in resources/. The workflow's own history goes in
        # the same store, under other keys.
        await client.save_state(
            "statestore", f"last-reading-{reading['sensorId']}", json.dumps(reading["hullTempC"])
        )
