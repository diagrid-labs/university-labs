import asyncio
import logging
import os
from datetime import timedelta

import dapr.ext.workflow as wf

from sensor_grid import hull_sensor

logger = logging.getLogger("engineering")

# The workflow runtime hosts the workflows and activities registered below. app.py starts it.
wfr = wf.WorkflowRuntime()


# How long the workflow waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the
# smoke test sets 5), and the default is 300 seconds. It is read once when the app starts, not in
# the workflow code: Dapr replays that code, and a value read there could change between a run and
# its replay.
def inspection_wait() -> timedelta:
    value = os.environ.get("INSPECTION_TIMEOUT_SECONDS", "")
    seconds = int(value) if value.isdecimal() and int(value) > 0 else 300
    return timedelta(seconds=seconds)


INSPECTION_WAIT = inspection_wait()


# The same repair as the HullRepair actor in sensor-grid, as straight-line code: drone, patch,
# cure, wait for the inspection, restore. The actor needs a stage, two reminders and an
# unregister for this. Here Dapr keeps the position: every yield is a checkpoint, and after a
# restart the workflow carries on at the line it was waiting on, with the timer and the timeout
# still running. Because Dapr replays this function from the top, it must be deterministic: no
# clock, random numbers or I/O here. Everything that touches the outside world is an activity.
@wfr.workflow(name="HullRepairWorkflow")
def hull_repair_workflow(ctx: wf.DaprWorkflowContext, repair: dict):
    # The custom status is a value you choose. The GET endpoint shows it, so you can see what the
    # workflow is doing without reading its history.
    ctx.set_custom_status("CURING")
    yield ctx.call_activity(dispatch_drone_activity, input=repair)
    yield ctx.call_activity(apply_patch_activity, input=repair)

    # A durable timer: it lives in the Scheduler, so it survives a restart of the app.
    yield ctx.create_timer(timedelta(seconds=10))
    # Dapr replays this function after a restart, so log only when it is not replaying. Each
    # line then prints once.
    if not ctx.is_replaying:
        logger.info("engineering %s sealant cured", repair["repairId"])

    ctx.set_custom_status("AWAITING_INSPECTION")
    # Waits for the external event InspectionPassed or for the timeout timer, whichever comes
    # first. An event that came in during the cure is kept by Dapr, and the yield below returns
    # at once. The one that loses is not cancelled: when the event wins, the timer stays pending,
    # and when it fires later nothing waits for it, so the workflow ignores it.
    inspection = ctx.wait_for_external_event("InspectionPassed")
    timeout = ctx.create_timer(INSPECTION_WAIT)
    winner = yield wf.when_any([inspection, timeout])
    if winner == inspection:
        if not ctx.is_replaying:
            logger.info("engineering %s inspection passed", repair["repairId"])
        result = "RESTORED"
    else:
        # The timeout ran out first. The sensor is still handed back, with another result.
        result = "ESCALATED"

    # The activity calls the HullSensor actor, and that call can fail while sensor-grid is
    # restarting. An activity that fails without a retry policy fails the whole workflow, and the
    # sensor would stay in maintenance for good. With a policy the workflow waits (a durable
    # timer) and calls the activity again. complete_repair sets the same values every time, so
    # repeating it is safe.
    retry = wf.RetryPolicy(
        max_number_of_attempts=5, first_retry_interval=timedelta(seconds=1), backoff_coefficient=2.0
    )
    yield ctx.call_activity(
        restore_sensor_activity,
        input={"repairId": repair["repairId"], "sensorId": repair["sensorId"], "result": result},
        retry_policy=retry,
    )

    # The workflow's return value is its output. The key order is the JSON key order.
    return {"repairId": repair["repairId"], "sensorId": repair["sensorId"], "result": result}


# Activities are where a workflow touches the outside world. In this demo they only simulate the
# work: a drone flight and a patch take about a second each. Dapr runs an activity at least once.
@wfr.activity(name="DispatchDroneActivity")
async def dispatch_drone_activity(ctx: wf.WorkflowActivityContext, repair: dict) -> None:
    await asyncio.sleep(1)
    logger.info("engineering %s drone dispatched to %s", repair["repairId"], repair["sensorId"])


@wfr.activity(name="ApplyPatchActivity")
async def apply_patch_activity(ctx: wf.WorkflowActivityContext, repair: dict) -> None:
    await asyncio.sleep(1)
    logger.info("engineering %s patch applied", repair["repairId"])


# Runs either way, with RESTORED after the inspection or ESCALATED after the timeout, and hands
# the sensor back: it calls complete_repair on the HullSensor actor in sensor-grid. The actor call
# is in an activity because workflow code is replayed, and a call made there would be repeated on
# every replay. Dapr runs an activity at least once, which is why complete_repair is idempotent.
@wfr.activity(name="RestoreSensorActivity")
async def restore_sensor_activity(ctx: wf.WorkflowActivityContext, restore: dict) -> None:
    await hull_sensor(restore["sensorId"]).complete_repair(restore["result"])
    logger.info("engineering %s %s restored", restore["repairId"], restore["sensorId"])
