package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// An activity is where the real work happens: it may use the clock, I/O and Thread.sleep, which
// the workflow must not. Dapr runs it at least once, and remembers its result.
public class CheckSignalActivity implements WorkflowActivity {

    private static final Logger log = LoggerFactory.getLogger(CheckSignalActivity.class);

    @Override
    public Object run(WorkflowActivityContext ctx) {
        DiagnoseSensorWorkflow.Diagnostics diagnostics = ctx.getInput(DiagnoseSensorWorkflow.Diagnostics.class);
        // A simulated check that takes a second. A fixed result keeps the demo predictable.
        try {
            TimeUnit.SECONDS.sleep(1);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(e);
        }
        log.info("engineering {} signal -42 dB", diagnostics.runId());
        return -42;
    }
}
