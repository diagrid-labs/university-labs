using System.Text.RegularExpressions;

namespace Operations;

// The input rules, the same in every language of the track. The endpoints check them before
// they call an actor.
public static partial class Validation
{
    public const int MaxCount = 1000;

    // Hold IDs are lowercase letters, digits and dashes, at most 32 characters.
    public static bool IsValidId(string id) => IdPattern().IsMatch(id);

    // A count is a whole number from 1 to 1000. A missing count is null.
    public static bool IsValidCount(int? count) => count is >= 1 and <= MaxCount;

    // \z ends the match at the very end; $ would also accept a trailing newline.
    [GeneratedRegex(@"^[a-z0-9-]{1,32}\z")]
    private static partial Regex IdPattern();
}
