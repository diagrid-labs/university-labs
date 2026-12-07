using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;

// The HTTP contract. The property order is the JSON key order.

// Both fields are required. A field is null when it is missing.
record RepairStartRequest(string? RepairId, string? SensorId) : IBindableFromHttpContext<RepairStartRequest>
{
    // A body that can't be read (broken JSON, an ID that is not a string) becomes a request
    // without IDs, so the endpoint answers INVALID_ID instead of ASP.NET's own 400.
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
record RepairAccepted(string RepairId);

// CustomStatus is what the workflow last set: CURING or AWAITING_INSPECTION. Output is null until
// the workflow is COMPLETED.
record RepairView<T>(string RepairId, string Status, string? CustomStatus, T? Output);

record ErrorBody(string Error);

// The input rules, the same in every language of the track.
static partial class Validation
{
    // Lowercase letters, digits and dashes, at most 40 characters. \z, because $ would also
    // accept a trailing newline.
    public static bool IsValidId(string? id) => id is not null && IdPattern().IsMatch(id);

    [GeneratedRegex(@"^[a-z0-9-]{1,40}\z")]
    private static partial Regex IdPattern();
}
