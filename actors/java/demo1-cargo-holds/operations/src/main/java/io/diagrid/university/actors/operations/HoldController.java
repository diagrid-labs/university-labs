package io.diagrid.university.actors.operations;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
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
    HoldView addCrates(@PathVariable String holdId, @RequestBody(required = false) String body) {
        validation.requireValidId(holdId);
        AddCratesRequest request = validation.requireValidRequest(body == null ? "" : body);

        // The actor call is a Mono. The controller blocks on it; the actor never does.
        int crates = proxies.hold(holdId).addCrates(request.count()).block();
        return new HoldView(holdId, crates);
    }

    @GetMapping("/holds/{holdId}")
    HoldView getHold(@PathVariable String holdId) {
        validation.requireValidId(holdId);

        // Calling a hold that was never loaded activates it, and it starts with 0 crates.
        int crates = proxies.hold(holdId).getCrates().block();
        return new HoldView(holdId, crates);
    }
}
