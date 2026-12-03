package io.diagrid.university.workflowsactors.sensorgrid;

import java.util.Objects;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/actor-repairs")
class RepairController {

    // What a start or an accepted inspection answers (202).
    record RepairAccepted(String repairId) {
    }

    private final ActorProxies proxies;
    private final Validation validation;

    RepairController(ActorProxies proxies, Validation validation) {
        this.proxies = proxies;
        this.validation = validation;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    RepairAccepted startRepair(
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        Validation.StartRequest request = validation.parse(contentType, body);
        validation.requireValidId(request.repairId());
        validation.requireValidId(request.sensorId());

        // The actor call is a Mono. The controller blocks on it; the actor never does. The call
        // answers after the drone and the patch, about 2 seconds. The cure runs on after that.
        proxies.repair(request.repairId()).start(request.sensorId()).block();
        return new RepairAccepted(request.repairId());
    }

    @GetMapping("/{repairId}")
    RepairView getRepair(@PathVariable String repairId) {
        validation.requireValidId(repairId);

        RepairView view = Objects.requireNonNull(proxies.repair(repairId).getStatus().block(),
                "getStatus returned no value");
        // A repair that was never started has no state, and the actor reports the stage NONE.
        if (view.stage().equals(HullRepairActor.NO_STAGE)) {
            throw new ApiErrors.RepairNotFoundException();
        }
        return view;
    }

    @PostMapping("/{repairId}/inspection")
    ResponseEntity<?> passInspection(@PathVariable String repairId) {
        validation.requireValidId(repairId);

        InspectionResult inspection = Objects.requireNonNull(proxies.repair(repairId).passInspection().block(),
                "passInspection returned no value");
        // The actor answers a refusal as a value. The controller turns it into a 409.
        return inspection.ok()
                ? ResponseEntity.accepted().body(new RepairAccepted(repairId))
                : ResponseEntity.status(HttpStatus.CONFLICT).body(new ApiErrors.ErrorBody(inspection.reason()));
    }
}
