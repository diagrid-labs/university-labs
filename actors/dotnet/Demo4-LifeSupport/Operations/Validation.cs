using System.Text.RegularExpressions;

namespace Operations;

// The input rule, the same in every language of the track. The endpoints check it before they
// call an actor.
public static partial class Validation
{
    // Deck IDs are lowercase letters, digits and dashes, at most 32 characters.
    public static bool IsValidId(string id) => IdPattern().IsMatch(id);

    // \z ends the match at the very end; $ would also accept a trailing newline.
    [GeneratedRegex(@"^[a-z0-9-]{1,32}\z")]
    private static partial Regex IdPattern();
}
