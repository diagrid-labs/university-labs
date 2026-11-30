package io.diagrid.university.actors.operations;

import io.dapr.client.DaprClient;
import io.dapr.client.domain.State;
import java.time.Duration;
import java.util.Objects;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

@RestController
class FrenzyController {

    private static final Logger log = LoggerFactory.getLogger(FrenzyController.class);

    private static final int CALLS = 100;
    private static final String STATE_STORE = "statestore";

    private final ActorProxies proxies;
    private final Validation validation;
    private final DaprClient daprClient;

    FrenzyController(ActorProxies proxies, Validation validation, DaprClient daprClient) {
        this.proxies = proxies;
        this.validation = validation;
        this.daprClient = daprClient;
    }

    // mode is optional so a missing mode reaches our own check: Spring would answer a missing
    // required parameter with its own 400 body.
    @PostMapping("/holds/{holdId}/frenzy")
    FrenzyResult frenzy(@PathVariable String holdId, @RequestParam(required = false) String mode) {
        validation.requireValidId(holdId);
        validation.requireValidMode(mode);

        int actual;
        long startedAt;
        long elapsedNanos;
        if ("actor".equals(mode)) {
            // The lesson: Dapr queues the calls per actor ID and runs them one at a time, so each
            // addCrates reads and writes without another call in between. All 100 land. The price
            // is in durationMs: a single busy actor ID is a bottleneck.
            CargoHold hold = proxies.hold(holdId);
            hold.emptyHold().block();

            startedAt = System.nanoTime();
            // flatMap subscribes to up to 100 calls at once, so they are all in flight together.
            Flux.range(0, CALLS).flatMap(i -> hold.addCrates(1), CALLS).blockLast();
            elapsedNanos = System.nanoTime() - startedAt;

            actual = Objects.requireNonNull(hold.getCrates().block(), "getCrates returned no value");
        } else {
            // The same read-modify-write, straight against the State API: no actor, no ETag.
            String key = "frenzy-" + holdId;
            daprClient.saveState(STATE_STORE, key, 0).block();

            startedAt = System.nanoTime();
            Flux.range(0, CALLS)
                    .flatMap(i -> daprClient.getState(STATE_STORE, key, Integer.class)
                            // Stands in for the real work a handler does between its read and its
                            // write (a price lookup, a validation call). Every call reads before
                            // any call writes, so the writes overwrite each other and the count
                            // ends far below 100.
                            .flatMap(state -> Mono.delay(Duration.ofMillis(20))
                                    .then(daprClient.saveState(STATE_STORE, key, counter(state) + 1))),
                            CALLS)
                    .blockLast();
            elapsedNanos = System.nanoTime() - startedAt;

            actual = counter(Objects.requireNonNull(
                    daprClient.getState(STATE_STORE, key, Integer.class).block(), "state read returned nothing"));
        }

        long durationMs = elapsedNanos / 1_000_000;
        log.info("operations frenzy {} mode={} expected={} actual={} durationMs={}",
                holdId, mode, CALLS, actual, durationMs);
        return new FrenzyResult(mode, CALLS, actual, durationMs);
    }

    // The frenzy saves 0 before it starts, so the key always has a value.
    private static int counter(State<Integer> state) {
        return Objects.requireNonNull(state.getValue(), "frenzy counter has no value");
    }
}
