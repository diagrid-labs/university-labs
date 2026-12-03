from datetime import timedelta

import dapr.ext.workflow as wf

from sensor_grid import hull_sensor

# The workflow runtime hosts the workflows and activities registered below. app.py starts it.
wfr = wf.WorkflowRuntime()


# Task chaining over a list: one activity per sensor, one after the other. Every yield is a
# checkpoint: Dapr saves the workflow's progress after each finished activity. After a crash the
# workflow restarts, skips the nodes that are done and carries on with the first one that isn't.
# Because Dapr replays this function from the top, it must be deterministic: no clock, random
# numbers or I/O here. The actor calls happen in the activity.
@wfr.workflow(name="FirmwareRolloutWorkflow")
def firmware_rollout_workflow(ctx: wf.DaprWorkflowContext, rollout: dict):
    # An actor call that fails while the apps are going down ("context canceled") is a failed
    # activity, and an activity that fails without a retry policy fails the whole workflow.
    # With a policy the workflow waits (a durable timer, which survives the restart) and
    # calls the activity again.
    retry = wf.RetryPolicy(
        max_number_of_attempts=5, first_retry_interval=timedelta(seconds=1), backoff_coefficient=2.0
    )

    for sensor_id in rollout["sensors"]:
        yield ctx.call_activity(
            install_firmware_activity,
            input={"sensorId": sensor_id, "version": rollout["version"]},
            retry_policy=retry,
        )

    # The workflow's return value is its output. The key order is the JSON key order.
    return {"version": rollout["version"], "sensors": rollout["sensors"]}


# The activity calls the HullSensor actor in sensor-grid. Dapr runs an activity at least once:
# when the app crashes while it is running (here: during the 3 second install), the activity
# runs again after the restart. That is why install_firmware has to be idempotent: installing
# a version a sensor already has changes nothing.
@wfr.activity(name="InstallFirmwareActivity")
async def install_firmware_activity(ctx: wf.WorkflowActivityContext, install: dict) -> str:
    return await hull_sensor(install["sensorId"]).install_firmware(install["version"])
