using Dapr.Client;
using Dapr.Workflow;

// The activity writes the reading with the State API: one write, like the actor makes. It is a
// plain key-value save, so there is no read-modify-write and no lost update, in either way.
// The key is engineering's own (engineering||last-reading-node-a1), not the actor's.
class StoreReadingActivity(DaprClient daprClient) : WorkflowActivity<ReadingInput, object?>
{
    public override async Task<object?> RunAsync(WorkflowActivityContext context, ReadingInput input)
    {
        await daprClient.SaveStateAsync("statestore", $"last-reading-{input.SensorId}", input.HullTempC);
        return null;
    }
}
