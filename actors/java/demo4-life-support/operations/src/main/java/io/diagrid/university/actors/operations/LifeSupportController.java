package io.diagrid.university.actors.operations;

import java.util.Objects;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
class LifeSupportController {

    private final ActorProxies proxies;
    private final Validation validation;

    LifeSupportController(ActorProxies proxies, Validation validation) {
        this.proxies = proxies;
        this.validation = validation;
    }

    // 202: the work happens later, when the timer and the reminder fire.
    @PostMapping("/life-support/{deckId}/start")
    @ResponseStatus(HttpStatus.ACCEPTED)
    void start(@PathVariable String deckId) {
        validation.requireValidId(deckId);

        // The proxy only names the actor type and the ID. Dapr activates the deck's actor, and the
        // actor registers its own timer and reminder. The controller blocks; the actor never does.
        proxies.deck(deckId).start().block();
    }

    @PostMapping("/life-support/{deckId}/stop")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void stop(@PathVariable String deckId) {
        validation.requireValidId(deckId);

        proxies.deck(deckId).stop().block();
    }

    @GetMapping("/life-support/{deckId}")
    LifeSupportView getStatus(@PathVariable String deckId) {
        validation.requireValidId(deckId);

        LifeSupportStatus status = Objects.requireNonNull(
                proxies.deck(deckId).getStatus().block(), "getStatus returned no value");
        return new LifeSupportView(deckId, status.airChecks(), status.scrubberCycles());
    }
}
