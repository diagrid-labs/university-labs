using Dapr.Workflow;

// A workflow with a single step: store one reading. It is as small as a workflow gets, and it
// still writes everything that makes a workflow durable: its metadata, its custom status and six
// history events (the start, the activity scheduled, the activity completed, the completion, and
// a marker each time the workflow code ran). That is 8 keys in the state store for one reading,
// and they stay there until the workflow is purged.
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
