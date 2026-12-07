package io.diagrid.university.workflowsactors.engineering;

import io.dapr.client.DaprClient;
import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;

// The activity saves the reading with the State API: one value, written and not read back. Dapr
// runs an activity at least once, and saving the same value twice changes nothing.
public class StoreReadingActivity implements WorkflowActivity {

    private final DaprClient daprClient;

    // The runtime would create an activity by reflection, with no way to hand it the client. The
    // runtime also accepts an activity instance (see EngineeringApplication), so the client comes
    // in through the constructor like any other Spring dependency.
    StoreReadingActivity(DaprClient daprClient) {
        this.daprClient = daprClient;
    }

    @Override
    public Object run(WorkflowActivityContext ctx) {
        RecordReadingWorkflow.ReadingInput input = ctx.getInput(RecordReadingWorkflow.ReadingInput.class);
        // "statestore" is the component name in resources/. The workflow's own history goes in the
        // same store, under other keys. An activity may block: the result is what Dapr remembers.
        daprClient.saveState("statestore", "last-reading-" + input.sensorId(), input.hullTempC()).block();
        return null;
    }
}
