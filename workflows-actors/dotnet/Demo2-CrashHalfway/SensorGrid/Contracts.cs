using System.Reflection;
using System.Text.Json;

namespace SensorGrid;

// The HTTP contract. The property order is the JSON key order.

// The body of POST /sensors/{sensorId}/readings. HullTempC is null when it is missing.
public record ReadingRequest(double? HullTempC) : IBindableFromHttpContext<ReadingRequest>
{
    // ASP.NET answers a body it can't read ({"hullTempC":"95"}, no JSON at all) with its own 400
    // before the endpoint runs. Binding the body here instead turns such a body into a request
    // without a reading, so the endpoint answers it like any other bad reading: INVALID_READING.
    public static async ValueTask<ReadingRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new ReadingRequest(HullTempC: null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<ReadingRequest>(context.RequestAborted)
                ?? new ReadingRequest(HullTempC: null);
        }
        catch (JsonException)
        {
            return new ReadingRequest(HullTempC: null);
        }
    }
}

// LastReading is null until the sensor reports for the first time. Firmware is "2.3" until a
// rollout installs another version.
public record SensorView(string SensorId, double? LastReading, int Readings, string Firmware);

// The body of POST /hubs/{hubId}/rollout. Version is null when it is missing, and the endpoint
// then rolls out 2.4.
public record RolloutRequest(string? Version) : IBindableFromHttpContext<RolloutRequest>
{
    // No body is a request without a version (the default). A body that can't be read, such as
    // broken JSON or a version that is not a string, gets an empty version, so the endpoint
    // answers INVALID_VERSION instead of ASP.NET's own 400.
    public static async ValueTask<RolloutRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new RolloutRequest(Version: null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<RolloutRequest>(context.RequestAborted)
                ?? new RolloutRequest(Version: null);
        }
        catch (JsonException)
        {
            return new RolloutRequest(Version: "");
        }
    }
}

// One node of a hub and the firmware it runs.
public record SensorFirmware(string SensorId, string Firmware);

// What a finished rollout answers: the version and what each node runs.
public record RolloutResult(string HubId, string Version, IReadOnlyList<SensorFirmware> Sensors);

// What a hub reports: the firmware of each of its nodes.
public record HubView(string HubId, IReadOnlyList<SensorFirmware> Sensors);

public record ErrorBody(string Error);
