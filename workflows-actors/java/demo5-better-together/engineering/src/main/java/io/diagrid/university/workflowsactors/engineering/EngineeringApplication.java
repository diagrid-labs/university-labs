package io.diagrid.university.workflowsactors.engineering;

import io.dapr.actors.client.ActorClient;
import io.dapr.config.Properties;
import io.dapr.durabletask.DurableTaskClient;
import io.dapr.durabletask.DurableTaskGrpcClientBuilder;
import io.dapr.utils.NetworkUtils;
import io.dapr.workflows.client.DaprWorkflowClient;
import io.dapr.workflows.runtime.WorkflowRuntime;
import io.dapr.workflows.runtime.WorkflowRuntimeBuilder;
import io.grpc.ManagedChannel;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationListener;
import org.springframework.context.annotation.Bean;

@SpringBootApplication
public class EngineeringApplication {

    public static void main(String[] args) {
        SpringApplication.run(EngineeringApplication.class, args);
    }

    // One workflow client per app: it starts workflows, raises events and inspects workflows over
    // a gRPC connection to the sidecar. DaprWorkflowClient is AutoCloseable, so Spring closes it
    // on shutdown.
    @Bean
    DaprWorkflowClient daprWorkflowClient() {
        return new DaprWorkflowClient();
    }

    // The workflow client's state object has no custom status in this SDK version, so the GET
    // endpoint reads it with the durable task client underneath, over its own gRPC channel to
    // the sidecar. Spring closes the channel on shutdown.
    @Bean(destroyMethod = "shutdown")
    ManagedChannel sidecarChannel() {
        return NetworkUtils.buildGrpcManagedChannel(new Properties());
    }

    @Bean
    DurableTaskClient durableTaskClient(ManagedChannel sidecarChannel) {
        return new DurableTaskGrpcClientBuilder().grpcChannel(sidecarChannel).build();
    }

    // One actor client per app, also over gRPC to the sidecar. The restore activity uses it to
    // call the HullSensor actors in sensor-grid. ActorClient is AutoCloseable too.
    @Bean
    ActorClient actorClient() {
        return new ActorClient();
    }

    @Bean
    SensorGridClient sensorGridClient(ActorClient actorClient) {
        return new SensorGridClient(actorClient);
    }

    // The workflow runtime connects to the sidecar and runs the workflow and activity code it is
    // sent. WorkflowRuntime is AutoCloseable, so Spring closes it on shutdown. Register each one
    // under an explicit name: by default Java uses the fully qualified class name, and every
    // language in this track uses the same short names. The workflow and the first two activities
    // are registered by class and created by reflection, which is why those classes are public.
    // RestoreSensorActivity is registered as an instance, because it needs the SensorGridClient.
    @Bean
    WorkflowRuntime workflowRuntime(SensorGridClient sensorGrid) {
        return new WorkflowRuntimeBuilder()
                .registerWorkflow("HullRepairWorkflow", HullRepairWorkflow.class)
                .registerActivity("DispatchDroneActivity", DispatchDroneActivity.class)
                .registerActivity("ApplyPatchActivity", ApplyPatchActivity.class)
                .registerActivity("RestoreSensorActivity", new RestoreSensorActivity(sensorGrid))
                .build();
    }

    // Start the runtime once the app is ready. false: don't block, keep listening for work in the
    // background.
    @Bean
    ApplicationListener<ApplicationReadyEvent> startWorkflowRuntime(WorkflowRuntime workflowRuntime) {
        return event -> workflowRuntime.start(false);
    }
}
