using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;

// The HTTP contract. The property order is the JSON key order.

// Both fields are optional. A missing, null or empty runId becomes diag- plus 8 hex characters,
// and a missing sensorId becomes node-a1, in the endpoint.
record DiagnosticsRequest(string? RunId, string? SensorId) : IBindableFromHttpContext<DiagnosticsRequest>
{
    // No body is a request with the defaults. A body that can't be read, such as broken JSON or an
    // ID that is not a string, gets IDs that never pass the check, so the endpoint answers
    // INVALID_ID instead of ASP.NET's own 400.
    public static async ValueTask<DiagnosticsRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new DiagnosticsRequest(null, null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<DiagnosticsRequest>(context.RequestAborted)
                ?? new DiagnosticsRequest(null, null);
        }
        catch (JsonException)
        {
            return new DiagnosticsRequest(Unreadable, Unreadable);
        }
    }

    private const string Unreadable = "!";
}

record DiagnosticsStarted(string RunId);

record WorkflowView<T>(string RunId, string Status, T? Output);

record ErrorBody(string Error);

// The input rules, the same in every language of the track.
static partial class Validation
{
    // Lowercase letters, digits and dashes, at most 40 characters. \z, because $ would also
    // accept a trailing newline.
    public static bool IsValidId(string id) => IdPattern().IsMatch(id);

    [GeneratedRegex(@"^[a-z0-9-]{1,40}\z")]
    private static partial Regex IdPattern();
}
