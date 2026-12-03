package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// Runs either way, with RESTORED after the inspection or ESCALATED after the timeout, and hands
// the sensor back: it calls the HullSensor actor in sensor-grid, which sets itself to active.
// The call is in an activity, not in the workflow code: Dapr replays the workflow from the top,
// and a call made there would run again on every replay. An activity runs at least once, and
// completeRepair sets the same values each time, so a repeated call is safe.
public class RestoreSensorActivity implements WorkflowActivity {

    private static final Logger log = LoggerFactory.getLogger(RestoreSensorActivity.class);

    private final SensorGridClient sensorGrid;

    // The runtime would create an activity by reflection, with no way to hand it the client. The
    // runtime also accepts an activity instance (see EngineeringApplication), so the client comes
    // in through the constructor like any other Spring dependency.
    RestoreSensorActivity(SensorGridClient sensorGrid) {
        this.sensorGrid = sensorGrid;
    }

    @Override
    public Object run(WorkflowActivityContext ctx) {
        HullRepairWorkflow.RestoreInput input = ctx.getInput(HullRepairWorkflow.RestoreInput.class);
        // The proxy call is a Mono. An activity may block: it runs on its own thread, and the
        // result is what Dapr remembers.
        sensorGrid.hullSensor(input.sensorId()).completeRepair(input.result()).block();
        log.info("engineering {} {} restored", input.repairId(), input.sensorId());
        return null;
    }
}
