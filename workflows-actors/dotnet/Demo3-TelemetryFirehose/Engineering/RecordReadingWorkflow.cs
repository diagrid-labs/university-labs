using Dapr.Workflow;

// A workflow with a single step: store one reading. It is as small as a workflow gets, and it
// still writes everything that makes a workflow durable. Dapr saves the workflow's metadata and
// custom status, and one history event for each thing that happened (started, activity
// scheduled, activity completed, completed): 8 keys in the state store for one reading. They
// stay there until the workflow is purged.
class RecordReadingWorkflow : Workflow<ReadingInput, object?>
{
    public override async Task<object?> RunAsync(WorkflowContext context, ReadingInput input)
    {
        await context.CallActivityAsync(nameof(StoreReadingActivity), input);
        // The workflow has no output.
        return null;
    }
}

record ReadingInput(string SensorId, double HullTempC);
