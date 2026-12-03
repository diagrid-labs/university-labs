using System.Text.RegularExpressions;

// The HTTP contract. The property order is the JSON key order.

// The answer of POST /sensors/{sensorId}/burst. Mode is "actor" or "workflow".
record BurstResult(string Mode, int Readings, long DurationMs);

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
