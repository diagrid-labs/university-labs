using System.Reflection;
using System.Text.Json;

namespace Operations;

// The HTTP contract. The property order is the JSON key order.

// The body of POST /holds/{holdId}/crates. Count is null when it is missing.
public record AddCratesRequest(int? Count) : IBindableFromHttpContext<AddCratesRequest>
{
    // ASP.NET answers a body it can't read ({"count":2.5}, {"count":"5"}, no JSON at all) with its
    // own 400 before the endpoint runs. Binding the body here instead turns such a body into a
    // request without a count, so the endpoint answers it like any other bad count: INVALID_COUNT.
    public static async ValueTask<AddCratesRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new AddCratesRequest(Count: null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<AddCratesRequest>(context.RequestAborted)
                ?? new AddCratesRequest(Count: null);
        }
        catch (JsonException)
        {
            return new AddCratesRequest(Count: null);
        }
    }
}

public record HoldView(string HoldId, int Crates);

// The result of POST /holds/{holdId}/frenzy. Actual is the final count; Expected is always 100.
public record FrenzyResult(string Mode, int Expected, int Actual, long DurationMs);

public record ErrorBody(string Error);
