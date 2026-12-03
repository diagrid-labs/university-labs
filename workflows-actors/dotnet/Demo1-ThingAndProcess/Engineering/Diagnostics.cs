// The HTTP contract. The property order is the JSON key order.

// Both fields are optional. A missing, null or empty runId becomes diag- plus 8 hex characters,
// and a missing sensorId becomes node-a1, in the endpoint.
record DiagnosticsRequest(string? RunId, string? SensorId);

record DiagnosticsStarted(string RunId);

record WorkflowView<T>(string RunId, string Status, T? Output);
