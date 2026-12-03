using System.Text.RegularExpressions;

namespace SensorGrid;

// The input rules, the same in every language of the track. The endpoints check them before
// they call an actor.
public static partial class Validation
{
    // Repair and sensor IDs are lowercase letters, digits and dashes, at most 40 characters.
    public static bool IsValidId(string? id) => id is not null && IdPattern().IsMatch(id);

    // \z ends the match at the very end; $ would also accept a trailing newline.
    [GeneratedRegex(@"^[a-z0-9-]{1,40}\z")]
    private static partial Regex IdPattern();
}
