using Microsoft.AspNetCore.Diagnostics;

namespace SensorGrid;

// Turns any failed actor call (the sidecar is down, the actor threw) into the error body, in one
// place, so the endpoints only describe the happy path.
public sealed class ActorErrorHandler(ILogger<ActorErrorHandler> logger) : IExceptionHandler
{
    public async ValueTask<bool> TryHandleAsync(HttpContext context, Exception exception, CancellationToken cancellationToken)
    {
        logger.LogWarning("sensor-grid actor call failed: {Error}", exception.Message);
        context.Response.StatusCode = StatusCodes.Status500InternalServerError;
        await context.Response.WriteAsJsonAsync(new ErrorBody("ACTOR_CALL_FAILED"), cancellationToken);
        return true;
    }
}
