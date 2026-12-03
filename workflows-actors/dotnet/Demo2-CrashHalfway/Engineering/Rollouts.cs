using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;

// The HTTP contract. The property order is the JSON key order.

// Both fields are optional. A missing, null or empty rolloutId becomes rollout- plus 8 hex
// characters, in the endpoint. A missing or null version is 2.4.
record RolloutStartRequest(string? RolloutId, string? Version) : IBindableFromHttpContext<RolloutStartRequest>
{
    // No body is a request without a version (the default). A body that can't be read, such as
    // broken JSON or a version that is not a string, gets an empty version, so the endpoint
    // answers INVALID_VERSION instead of ASP.NET's own 400.
    public static async ValueTask<RolloutStartRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new RolloutStartRequest(null, null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<RolloutStartRequest>(context.RequestAborted)
                ?? new RolloutStartRequest(null, null);
        }
        catch (JsonException)
        {
            return new RolloutStartRequest(null, "");
        }
    }
}

record RolloutStarted(string RolloutId);

record WorkflowView<T>(string RolloutId, string Status, T? Output);

record ErrorBody(string Error);

// The input rules, the same in every language of the track.
static partial class Validation
{
    // Lowercase letters, digits and dashes, at most 40 characters. \z, because $ would also
    // accept a trailing newline.
    public static bool IsValidId(string id) => IdPattern().IsMatch(id);

    // A firmware version is two numbers with a dot, such as 2.4.
    public static bool IsValidVersion(string? version) => version is not null && VersionPattern().IsMatch(version);

    [GeneratedRegex(@"^[a-z0-9-]{1,40}\z")]
    private static partial Regex IdPattern();

    [GeneratedRegex(@"^[0-9]+\.[0-9]+\z")]
    private static partial Regex VersionPattern();
}
