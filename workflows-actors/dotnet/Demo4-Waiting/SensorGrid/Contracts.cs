using System.Reflection;
using System.Text.Json;

namespace SensorGrid;

// The HTTP contract. The property order is the JSON key order.

// The body of POST /actor-repairs. A field is null when it is missing.
public record RepairStartRequest(string? RepairId, string? SensorId) : IBindableFromHttpContext<RepairStartRequest>
{
    // ASP.NET answers a body it can't read (broken JSON, an ID that is not a string) with its own
    // 400 before the endpoint runs. Binding the body here instead turns such a body into a
    // request without IDs, so the endpoint answers it like any other bad ID: INVALID_ID.
    public static async ValueTask<RepairStartRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new RepairStartRequest(null, null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<RepairStartRequest>(context.RequestAborted)
                ?? new RepairStartRequest(null, null);
        }
        catch (JsonException)
        {
            return new RepairStartRequest(null, null);
        }
    }
}

// What a start or an accepted inspection answers (202).
public record RepairAccepted(string RepairId);

public record ErrorBody(string Error);
