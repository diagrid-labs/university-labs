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

// LastReading is null until the sensor reports for the first time.
public record SensorView(string SensorId, double? LastReading, int Readings);

public record ErrorBody(string Error);
