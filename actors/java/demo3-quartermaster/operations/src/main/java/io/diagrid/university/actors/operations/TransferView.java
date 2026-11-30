package io.diagrid.university.actors.operations;

// The response of POST /transfers: the new transfer count and both holds.
// The component order is the JSON key order.
record TransferView(int transfers, HoldView from, HoldView to) {
}
