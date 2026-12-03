package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.Workflow;
import io.dapr.workflows.WorkflowStub;

// A workflow with a single step: store one reading. It is as small as a workflow gets, and it
// still writes everything that makes a workflow durable. Dapr saves the workflow's metadata and
// custom status, and one history event for each thing that happened (started, activity
// scheduled, activity completed, completed): 8 keys in the state store for one reading. They
// stay there until the workflow is purged.
public class RecordReadingWorkflow implements Workflow {

    // The input of the workflow.
    record ReadingInput(String sensorId, double hullTempC) {
    }

    @Override
    public WorkflowStub create() {
        return ctx -> {
            ReadingInput input = ctx.getInput(ReadingInput.class);
            ctx.callActivity("StoreReadingActivity", input).await();
            // The workflow has no output.
            ctx.complete(null);
        };
    }
}
