package io.diagrid.university.actors.operations;

// Thrown by TransferController when the quartermaster refuses a transfer. The refusal crosses
// the actor call as a return value (TransferResult with ok = false); only here, at the HTTP
// edge, does it become an exception, so ApiErrors can turn it into a 409.
class TransferRefusedException extends RuntimeException {
    final String reason;

    TransferRefusedException(String reason) {
        super(reason);
        this.reason = reason;
    }
}
