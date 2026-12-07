package io.diagrid.university.workflowsactors.sensorgrid;

import java.util.Objects;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;

@RestController
class SensorController {

    private final ActorProxies proxies;
    private final Validation validation;

    SensorController(ActorProxies proxies, Validation validation) {
        this.proxies = proxies;
        this.validation = validation;
    }

    @PostMapping("/sensors/{sensorId}/readings")
    SensorView recordReading(@PathVariable String sensorId,
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        validation.requireValidId(sensorId);
        double hullTempC = validation.requireValidReading(contentType, body);

        // The actor call is a Mono. The controller blocks on it; the actor never does.
        return Objects.requireNonNull(proxies.sensor(sensorId).recordReading(hullTempC).block(),
                "recordReading returned no value");
    }

    @GetMapping("/sensors/{sensorId}")
    SensorView getSensor(@PathVariable String sensorId) {
        validation.requireValidId(sensorId);

        // Calling a sensor that was never loaded activates it, and it has no readings yet.
        return Objects.requireNonNull(proxies.sensor(sensorId).getStatus().block(),
                "getStatus returned no value");
    }

    // The call answers after the whole rollout, about 9 seconds: the hub installs the three nodes
    // one after the other, 3 seconds each. A body without a version rolls out 2.4.
    @PostMapping("/hubs/{hubId}/rollout")
    SensorHub.RolloutResult rolloutFirmware(@PathVariable String hubId,
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        validation.requireValidId(hubId);
        String version = validation.requireValidVersion(contentType, body);

        return Objects.requireNonNull(proxies.hub(hubId).rolloutFirmware(version).block(),
                "rolloutFirmware returned no value");
    }

    @GetMapping("/hubs/{hubId}")
    SensorHub.HubView getHub(@PathVariable String hubId) {
        validation.requireValidId(hubId);

        return Objects.requireNonNull(proxies.hub(hubId).getFirmware().block(),
                "getFirmware returned no value");
    }
}
