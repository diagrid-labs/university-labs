import logging
import time

import dapr.ext.workflow as wf

logger = logging.getLogger("engineering")

# The workflow runtime hosts the workflows and activities registered below. app.py starts it.
wfr = wf.WorkflowRuntime()


# Task chaining: run the three checks one after the other. Every yield is a checkpoint, so after
# a crash the chain carries on with the first check that has not finished.
# Because Dapr replays this function from the top, it must be deterministic: no clock, random
# numbers, I/O or sleep here. Those belong in activities.
# The workflow doesn't touch the HullSensor actor: it only runs the checks. (Dapr itself runs
# the workflow as an actor, but that is the sidecar's business, not this code.)
@wfr.workflow(name="DiagnoseSensorWorkflow")
def diagnose_sensor_workflow(ctx: wf.DaprWorkflowContext, diagnostics: dict):
    power = yield ctx.call_activity(check_power_activity, input=diagnostics)
    signal_db = yield ctx.call_activity(check_signal_activity, input=diagnostics)
    drift = yield ctx.call_activity(check_calibration_activity, input=diagnostics)

    # The verdict is the workflow's own decision: the checks pass when power is OK and the drift
    # is small. With the fixed check values it is always PASS.
    verdict = "PASS" if power == "OK" and drift < 1.0 else "FAIL"
    # Dapr runs this function again from the top after each yield, so the line is logged only
    # when the workflow is not replaying. That way it shows up once.
    if not ctx.is_replaying:
        logger.info("engineering %s verdict %s", diagnostics["runId"], verdict)
    # The workflow's return value is its output. The key order is the JSON key order.
    return {
        "sensorId": diagnostics["sensorId"],
        "power": power,
        "signalDb": signal_db,
        "calibrationDrift": drift,
        "verdict": verdict,
    }


@wfr.activity(name="CheckPowerActivity")
def check_power_activity(ctx: wf.WorkflowActivityContext, diagnostics: dict) -> str:
    # A simulated check that takes a second. A fixed result keeps the demo predictable.
    time.sleep(1)
    logger.info("engineering %s power OK", diagnostics["runId"])
    return "OK"


@wfr.activity(name="CheckSignalActivity")
def check_signal_activity(ctx: wf.WorkflowActivityContext, diagnostics: dict) -> int:
    time.sleep(1)
    logger.info("engineering %s signal -42 dB", diagnostics["runId"])
    return -42


@wfr.activity(name="CheckCalibrationActivity")
def check_calibration_activity(ctx: wf.WorkflowActivityContext, diagnostics: dict) -> float:
    time.sleep(1)
    logger.info("engineering %s calibration drift 0.4", diagnostics["runId"])
    return 0.4
