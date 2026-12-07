package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;

// The activity calls the HullSensor actor in sensor-grid. Dapr runs an activity at least once:
// when the app crashes while it is running (here: during the 3 second install), the activity runs
// again after the restart. That is why installFirmware has to be idempotent: installing a
// version a sensor already has changes nothing.
public class InstallFirmwareActivity implements WorkflowActivity {

    // The input of the activity.
    record InstallInput(String sensorId, String version) {
    }

    private final SensorGridClient sensorGrid;

    // The runtime would create an activity by reflection, with no way to hand it the client. The
    // runtime also accepts an activity instance (see EngineeringApplication), so the client comes
    // in through the constructor like any other Spring dependency.
    InstallFirmwareActivity(SensorGridClient sensorGrid) {
        this.sensorGrid = sensorGrid;
    }

    @Override
    public Object run(WorkflowActivityContext ctx) {
        InstallInput input = ctx.getInput(InstallInput.class);
        // The proxy call is a Mono. An activity may block: it runs on its own thread, and the
        // result is what Dapr remembers.
        return sensorGrid.hullSensor(input.sensorId()).installFirmware(input.version()).block();
    }
}
