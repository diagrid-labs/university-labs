package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.WorkflowActivity;
import io.dapr.workflows.WorkflowActivityContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// Runs either way, with RESTORED after the inspection or ESCALATED after the timeout. In this
// demo it only logs. Demo 5 makes it call the HullSensor actor.
public class RestoreSensorActivity implements WorkflowActivity {

    private static final Logger log = LoggerFactory.getLogger(RestoreSensorActivity.class);

    @Override
    public Object run(WorkflowActivityContext ctx) {
        HullRepairWorkflow.RestoreInput input = ctx.getInput(HullRepairWorkflow.RestoreInput.class);
        log.info("engineering {} {} restored", input.repairId(), input.sensorId());
        return null;
    }
}
