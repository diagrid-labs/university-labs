package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// Activities are where a workflow touches the outside world. In this demo they only simulate the
// work: a patch takes about a second. Dapr runs an activity at least once.
public class ApplyPatchActivity implements WorkflowActivity {

    private static final Logger log = LoggerFactory.getLogger(ApplyPatchActivity.class);

    @Override
    public Object run(WorkflowActivityContext ctx) {
        HullRepairWorkflow.RepairInput input = ctx.getInput(HullRepairWorkflow.RepairInput.class);
        try {
            TimeUnit.SECONDS.sleep(1);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(e);
        }
        log.info("engineering {} patch applied", input.repairId());
        return null;
    }
}
