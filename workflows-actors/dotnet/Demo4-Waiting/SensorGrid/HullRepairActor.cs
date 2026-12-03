using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;
using Dapr.Actors.Next.Core.Timers;

namespace SensorGrid;

// A workflow written by hand. One HullRepair actor exists per repair, and it runs the repair as a
// state machine: the `stage` in its state says where the repair is, two reminders move it forward,
// and one cancel stops the reminder that is no longer needed. You write and maintain all of that
// yourself. The same repair as a workflow (HullRepairWorkflow in the engineering app) is
// straight-line code.
//
//   Start               -> CURING             (reminder CureComplete, 10 s)
//   CureComplete        -> AWAITING_INSPECTION (reminder InspectionTimeout, 300 s)
//   PassInspection      -> COMPLETED, RESTORED (cancels InspectionTimeout)
//   InspectionTimeout   -> COMPLETED, ESCALATED
//
// It works, and it survives a restart: reminders live in the Scheduler. But there is no history of
// the steps and no way to ask what the repair is waiting for, except the stage you saved.
[DaprActor("HullRepair")]
public sealed class HullRepairActor(
    ActorActivationContext context, IActorReminderScheduler reminders, ILogger<HullRepairActor> logger) : Actor, IHullRepair
{
    private const string ActorType = "HullRepair";
    private const string Curing = "CURING";
    private const string AwaitingInspection = "AWAITING_INSPECTION";
    private const string Completed = "COMPLETED";
    private const string NoStage = "NONE";

    private static readonly TimeSpan CureTime = TimeSpan.FromSeconds(10);

    // How long a repair waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the
    // smoke test sets 5), and the default is 300 seconds.
    private static readonly TimeSpan InspectionWait = TimeSpan.FromSeconds(
        int.TryParse(Environment.GetEnvironmentVariable("INSPECTION_TIMEOUT_SECONDS"), out var seconds) && seconds > 0 ? seconds : 300);

    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    public async Task Start(string sensorId, CancellationToken cancellationToken = default)
    {
        // Starting a repair that already started changes nothing.
        if (await Stage(cancellationToken) != NoStage)
        {
            return;
        }

        // The drone and the patch run inside this turn, so the call answers after about 2 seconds.
        await Task.Delay(TimeSpan.FromSeconds(1), cancellationToken);
        logger.LogInformation("sensor-grid {RepairId} drone dispatched to {SensorId}", Id, sensorId);
        await Task.Delay(TimeSpan.FromSeconds(1), cancellationToken);
        logger.LogInformation("sensor-grid {RepairId} patch applied", Id);

        await State.SetAsync("sensorId", sensorId, cancellationToken);
        await State.SetAsync("stage", Curing, cancellationToken);
        await ScheduleOnce(nameof(CureComplete), CureTime, cancellationToken);
    }

    // Runs when the CureComplete reminder fires, 10 seconds after Start.
    public async Task CureComplete(CancellationToken cancellationToken = default)
    {
        if (await Stage(cancellationToken) != Curing)
        {
            return;
        }

        logger.LogInformation("sensor-grid {RepairId} sealant cured", Id);
        await State.SetAsync("stage", AwaitingInspection, cancellationToken);
        await ScheduleOnce(nameof(InspectionTimeout), InspectionWait, cancellationToken);
    }

    public async Task<InspectionResult> PassInspection(CancellationToken cancellationToken = default)
    {
        // The state machine's guard: an inspection means something only in this stage.
        if (await Stage(cancellationToken) != AwaitingInspection)
        {
            return new InspectionResult(false, "NOT_AWAITING_INSPECTION");
        }

        // The inspection came in time, so the timeout reminder must never fire.
        await reminders.CancelAsync(ActorType, Id, nameof(InspectionTimeout), cancellationToken);
        logger.LogInformation("sensor-grid {RepairId} inspection passed", Id);
        await Finish("RESTORED", cancellationToken);
        return new InspectionResult(true, null);
    }

    // Runs when the InspectionTimeout reminder fires: nobody inspected in time.
    public async Task InspectionTimeout(CancellationToken cancellationToken = default)
    {
        if (await Stage(cancellationToken) != AwaitingInspection)
        {
            return;
        }

        await Finish("ESCALATED", cancellationToken);
    }

    public async Task<RepairView> GetStatus(CancellationToken cancellationToken = default)
    {
        var sensorId = await State.TryGetAsync<string>("sensorId", cancellationToken);
        var result = await State.TryGetAsync<string>("result", cancellationToken);
        return new RepairView(Id.ToString(), sensorId?.Value ?? "", await Stage(cancellationToken), result?.Value);
    }

    // The restore step runs either way, with the result of the repair. In this demo it only logs.
    private async Task Finish(string result, CancellationToken cancellationToken)
    {
        var sensorId = (await State.TryGetAsync<string>("sensorId", cancellationToken))?.Value;
        logger.LogInformation("sensor-grid {RepairId} {SensorId} restored", Id, sensorId);
        await State.SetAsync("stage", Completed, cancellationToken);
        await State.SetAsync("result", result, cancellationToken);
    }

    private async Task<string> Stage(CancellationToken cancellationToken) =>
        (await State.TryGetAsync<string>("stage", cancellationToken))?.Value ?? NoStage;

    // A reminder that fires once. The reminder name is the actor method it calls. A period of
    // zero would fire non-stop in this SDK, so the period is a day and the TTL (time to live)
    // removes the reminder one second after its first firing.
    private ValueTask ScheduleOnce(string method, TimeSpan due, CancellationToken cancellationToken) =>
        reminders.ScheduleAsync(ActorType, Id, method, dueTime: due, period: TimeSpan.FromDays(1),
            argumentsJson: string.Empty, ttl: due + TimeSpan.FromSeconds(1), overwrite: true,
            cancellationToken: cancellationToken);
}
