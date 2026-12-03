using System.Text.RegularExpressions;

namespace SensorGrid;

// The input rules, the same in every language of the track. The endpoints check them before
// they call an actor.
public static partial class Validation
{
    public const double MinHullTempC = -273;
    public const double MaxHullTempC = 2000;

    // Sensor IDs are lowercase letters, digits and dashes, at most 40 characters.
    public static bool IsValidId(string id) => IdPattern().IsMatch(id);

    // A hull temperature is a number from -273 to 2000. A missing reading is null.
    public static bool IsValidReading(double? hullTempC) => hullTempC is >= MinHullTempC and <= MaxHullTempC;

    // \z ends the match at the very end; $ would also accept a trailing newline.
    [GeneratedRegex(@"^[a-z0-9-]{1,40}\z")]
    private static partial Regex IdPattern();
}
