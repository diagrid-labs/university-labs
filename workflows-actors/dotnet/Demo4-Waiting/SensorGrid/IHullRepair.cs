using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace SensorGrid;

// The contract of the HullRepair actor: one actor per repair.
[GenerateActorClient]
public interface IHullRepair : IActor
{
    // Dispatches the drone and applies the patch (about 2 seconds), then lets the sealant cure.
    Task Start(string sensorId, CancellationToken cancellationToken = default);

    // The chief engineer's inspection. Only accepted while the repair waits for it.
    Task<InspectionResult> PassInspection(CancellationToken cancellationToken = default);

    // Reads the repair. A repair that was never started has the stage NONE.
    Task<RepairView> GetStatus(CancellationToken cancellationToken = default);

    // The two reminder callbacks. A reminder calls the actor method that has the reminder's name.
    Task CureComplete(CancellationToken cancellationToken = default);

    Task InspectionTimeout(CancellationToken cancellationToken = default);
}

// Ok is false when the repair is not waiting for an inspection. Reason is then
// NOT_AWAITING_INSPECTION. Business refusals are return values, not exceptions.
public record InspectionResult(bool Ok, string? Reason);

// Stage is CURING, AWAITING_INSPECTION or COMPLETED. Result is null until the repair is
// COMPLETED, then RESTORED or ESCALATED. The property order is the JSON key order.
public record RepairView(string RepairId, string SensorId, string Stage, string? Result);
