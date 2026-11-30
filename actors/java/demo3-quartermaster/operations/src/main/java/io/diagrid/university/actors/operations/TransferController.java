package io.diagrid.university.actors.operations;

import java.util.Objects;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;

@RestController
class TransferController {

    // There is one quartermaster on the ship, so its actor ID is fixed.
    private static final String QUARTERMASTER_ID = "meridian";

    private final ActorProxies proxies;
    private final Validation validation;

    TransferController(ActorProxies proxies, Validation validation) {
        this.proxies = proxies;
        this.validation = validation;
    }

    // The body is a String and Validation parses it, so each field gets its own error and Spring's
    // own 400 never leaks.
    @PostMapping("/transfers")
    TransferView transfer(
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        TransferRequest request = validation.requireValidTransfer(contentType, body);

        // The controller calls only the quartermaster. The quartermaster calls the holds itself.
        TransferResult result = Objects.requireNonNull(
                proxies.quartermaster(QUARTERMASTER_ID).transfer(request).block(),
                "transfer returned no value");
        if (!result.ok()) {
            // The quartermaster returned the refusal as a value: a business answer, not a failed
            // call. Only here does it become an exception, which ApiErrors turns into a 409, not
            // the 500 of a failed actor call.
            throw new TransferRefusedException(result.reason());
        }
        return new TransferView(result.transfers(),
                new HoldView(request.from(), result.fromCrates()),
                new HoldView(request.to(), result.toCrates()));
    }

    @GetMapping("/quartermaster")
    QuartermasterView quartermaster() {
        Integer transfers = proxies.quartermaster(QUARTERMASTER_ID).getTransfers().block();
        return new QuartermasterView(Objects.requireNonNull(transfers, "getTransfers returned no value"));
    }
}
