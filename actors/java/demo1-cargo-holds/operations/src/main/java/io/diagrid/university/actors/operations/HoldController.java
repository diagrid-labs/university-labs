package io.diagrid.university.actors.operations;

import java.util.Objects;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;

@RestController
class HoldController {

    private final ActorProxies proxies;
    private final Validation validation;

    HoldController(ActorProxies proxies, Validation validation) {
        this.proxies = proxies;
        this.validation = validation;
    }

    @PostMapping("/holds/{holdId}/crates")
    HoldView addCrates(@PathVariable String holdId,
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        validation.requireValidId(holdId);
        AddCratesRequest request = validation.requireValidRequest(contentType, body);

        // The actor call is a Mono. The controller blocks on it; the actor never does.
        Integer crates = proxies.hold(holdId).addCrates(request.count()).block();
        return new HoldView(holdId, Objects.requireNonNull(crates, "addCrates returned no value"));
    }

    @GetMapping("/holds/{holdId}")
    HoldView getHold(@PathVariable String holdId) {
        validation.requireValidId(holdId);

        // Calling a hold that was never loaded activates it, and it starts with 0 crates.
        Integer crates = proxies.hold(holdId).getCrates().block();
        return new HoldView(holdId, Objects.requireNonNull(crates, "getCrates returned no value"));
    }
}
