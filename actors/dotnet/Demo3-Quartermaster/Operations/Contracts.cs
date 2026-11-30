using System.Reflection;
using System.Text.Json;

namespace Operations;

// The HTTP contract and the actor method types. The property order is the JSON key order.

// The body of POST /holds/{holdId}/crates. Count is null when it is missing.
public record AddCratesRequest(int? Count) : IBindableFromHttpContext<AddCratesRequest>
{
    // ASP.NET answers a body it can't read ({"count":2.5}, {"count":"5"}, no JSON at all) with its
    // own 400 before the endpoint runs. Binding the body here instead turns such a body into a
    // request without a count, so the endpoint answers it like any other bad count: INVALID_COUNT.
    public static async ValueTask<AddCratesRequest?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        if (!context.Request.HasJsonContentType())
        {
            return new AddCratesRequest(Count: null);
        }
        try
        {
            return await context.Request.ReadFromJsonAsync<AddCratesRequest>(context.RequestAborted)
                ?? new AddCratesRequest(Count: null);
        }
        catch (JsonException)
        {
            return new AddCratesRequest(Count: null);
        }
    }
}

// The body of POST /transfers, as sent. A field is null when it is missing or has the wrong JSON
// type, so the endpoint can answer each field with its own error.
public record TransferBody(string? From, string? To, int? Count) : IBindableFromHttpContext<TransferBody>
{
    // Reads the fields one by one instead of binding the whole body, so a bad count
    // ({"count":"5"}, {"count":2.5}) is INVALID_COUNT and doesn't hide valid IDs. A body that
    // isn't a JSON object has no fields at all, so it fails the first check: INVALID_ID.
    public static async ValueTask<TransferBody?> BindAsync(HttpContext context, ParameterInfo parameter)
    {
        var empty = new TransferBody(null, null, null);
        if (!context.Request.HasJsonContentType())
        {
            return empty;
        }
        try
        {
            using var json = await JsonDocument.ParseAsync(context.Request.Body, cancellationToken: context.RequestAborted);
            if (json.RootElement.ValueKind != JsonValueKind.Object)
            {
                return empty;
            }
            return new TransferBody(
                From: ReadString(json.RootElement, "from"),
                To: ReadString(json.RootElement, "to"),
                Count: json.RootElement.TryGetProperty("count", out var count)
                    && count.ValueKind == JsonValueKind.Number && count.TryGetInt32(out var value) ? value : null);
        }
        catch (JsonException)
        {
            return empty;
        }
    }

    private static string? ReadString(JsonElement body, string name) =>
        body.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;
}

public record HoldView(string HoldId, int Crates);

// What a CargoHold answers to RemoveCrates. Crates is the count after the call; on a refusal it
// is unchanged and Reason says why.
public record RemoveResult(bool Ok, int Crates, string? Reason);

// What the endpoint sends the Quartermaster actor, after validation.
public record TransferRequest(string From, string To, int Count);

// What the Quartermaster actor answers. Transfers is its count of successful transfers.
public record TransferResult(bool Ok, string? Reason, int Transfers, int FromCrates, int ToCrates);

// The response of POST /transfers: the new transfer count and both holds.
public record TransferView(int Transfers, HoldView From, HoldView To);

// The response of GET /quartermaster.
public record QuartermasterView(int Transfers);

public record ErrorBody(string Error);
