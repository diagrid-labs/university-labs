using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;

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

// LastReading is null until the sensor reports for the first time. Mode is "active" or
// "maintenance" (a repair is under way). Repairs counts the repairs started for this sensor.
// RepairId is only there in the answer to a reading that started a repair, and left out of the
// JSON otherwise.
public record SensorView(
    string SensorId, double? LastReading, int Readings, string Mode, int Repairs,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? RepairId = null);

// The body POSTed to engineering's /repairs to start a repair.
public record RepairRequest(string RepairId, string SensorId);

public record ErrorBody(string Error);
