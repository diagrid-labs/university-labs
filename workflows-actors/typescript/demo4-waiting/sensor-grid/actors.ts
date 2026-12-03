import { AbstractActor, Temporal } from "@dapr/dapr";

// The stages of a repair. NONE means it was never started, and the route turns it into a 404.
export type Stage = "NONE" | "CURING" | "AWAITING_INSPECTION" | "COMPLETED";

// The view getStatus returns. The field order is the JSON key order.
export interface RepairView {
  repairId: string;
  sensorId: string;
  stage: Stage;
  result: string | null;
}

// passInspection answers with a return value, not an error: a refusal is business as usual.
export interface InspectionResult {
  ok: boolean;
  reason: string | null;
}

// The contract callers program against. The route calls it through a proxy, and the actor
// implements it.
export interface HullRepairApi {
  start(sensorId: string): Promise<void>;
  passInspection(): Promise<InspectionResult>;
  getStatus(): Promise<RepairView>;
}

// How long the cure takes.
const CURE_TIME = Temporal.Duration.from({ seconds: 10 });

// How long a repair waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the
// smoke test sets 5), and the default is 300 seconds. It is read once when the app starts.
const inspectionSeconds = (): number => {
  const value = process.env.INSPECTION_TIMEOUT_SECONDS ?? "";
  return /^[0-9]+$/.test(value) && Number(value) > 0 ? Number(value) : 300;
};
const INSPECTION_WAIT = Temporal.Duration.from({ seconds: inspectionSeconds() });

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

// A workflow written by hand. One HullRepair actor exists per repair, and it runs the repair as a
// state machine: the `stage` in its state says where the repair is, two reminders move it
// forward, and one unregister stops the reminder that is no longer needed. You write and
// maintain all of that yourself. The same repair as a workflow (hullRepairWorkflow in the
// engineering app) is straight-line code.
//
//   start              -> CURING              (reminder CureComplete, 10 s)
//   CureComplete       -> AWAITING_INSPECTION (reminder InspectionTimeout, 300 s)
//   passInspection     -> COMPLETED, RESTORED (unregisters InspectionTimeout)
//   InspectionTimeout  -> COMPLETED, ESCALATED
//
// It works, and it survives a restart: reminders live in the Scheduler. But there is no history of
// the steps and no way to ask what the repair is waiting for, except the stage you saved.
export class HullRepair extends AbstractActor implements HullRepairApi {
  async start(sensorId: string): Promise<void> {
    // Starting a repair that already started changes nothing.
    if ((await this.stage()) !== "NONE") {
      return;
    }

    // The drone and the patch run inside this turn, so the call answers after about 2 seconds.
    await sleep(1000);
    console.log(`sensor-grid ${this.repairId()} drone dispatched to ${sensorId}`);
    await sleep(1000);
    console.log(`sensor-grid ${this.repairId()} patch applied`);

    // The SDK saves the state when the method returns, so there is no save call here.
    await this.getStateManager<string>().setState("sensorId", sensorId);
    await this.getStateManager<string>().setState("stage", "CURING");
    await this.scheduleOnce("CureComplete", CURE_TIME);
  }

  // The SDK calls receiveReminder for every reminder of this actor, and it passes only the state
  // that was registered with the reminder, not the reminder's name. That is why scheduleOnce puts
  // the name in the state: it is the only way to tell which step of the state machine is due.
  async receiveReminder(name: string): Promise<void> {
    if (name === "CureComplete") {
      await this.cureComplete();
    } else if (name === "InspectionTimeout") {
      await this.inspectionTimeout();
    } else {
      // A reminder this state machine doesn't know, for example one left from older code.
      console.warn(`sensor-grid ${this.repairId()} unknown reminder ${name}`);
    }
  }

  // CureComplete fires 10 seconds after start.
  private async cureComplete(): Promise<void> {
    // The state machine's guard: this step only makes sense in this stage.
    if ((await this.stage()) !== "CURING") {
      return;
    }

    console.log(`sensor-grid ${this.repairId()} sealant cured`);
    await this.getStateManager<string>().setState("stage", "AWAITING_INSPECTION");
    await this.scheduleOnce("InspectionTimeout", INSPECTION_WAIT);
  }

  async passInspection(): Promise<InspectionResult> {
    // The guard again: an inspection means something only in this stage.
    if ((await this.stage()) !== "AWAITING_INSPECTION") {
      return { ok: false, reason: "NOT_AWAITING_INSPECTION" };
    }

    // The inspection came in time, so the timeout reminder must never fire.
    await this.unregisterActorReminder("InspectionTimeout");
    console.log(`sensor-grid ${this.repairId()} inspection passed`);
    await this.finish("RESTORED");
    return { ok: true, reason: null };
  }

  // InspectionTimeout fires when nobody inspected in time.
  private async inspectionTimeout(): Promise<void> {
    if ((await this.stage()) !== "AWAITING_INSPECTION") {
      return;
    }

    await this.finish("ESCALATED");
  }

  async getStatus(): Promise<RepairView> {
    // tryGetState reports a missing key, and reading it doesn't create any state.
    const [, sensorId] = await this.getStateManager<string>().tryGetState("sensorId");
    const [, result] = await this.getStateManager<string>().tryGetState("result");
    // A key that was never saved comes back as undefined, which JSON would leave out: the
    // contract wants "result": null.
    return { repairId: this.repairId(), sensorId: sensorId ?? "", stage: await this.stage(), result: result ?? null };
  }

  // The restore step runs either way, with the result of the repair. In this demo it only logs.
  private async finish(result: string): Promise<void> {
    const [, sensorId] = await this.getStateManager<string>().tryGetState("sensorId");
    console.log(`sensor-grid ${this.repairId()} ${sensorId} restored`);
    await this.getStateManager<string>().setState("stage", "COMPLETED");
    await this.getStateManager<string>().setState("result", result);
  }

  private async stage(): Promise<Stage> {
    const [, stage] = await this.getStateManager<string>().tryGetState("stage");
    return (stage as Stage | null) ?? "NONE";
  }

  private repairId(): string {
    return this.getActorId().getId();
  }

  // A reminder that fires once: only a due time, no period. The state carries the reminder's
  // name (see receiveReminder).
  private async scheduleOnce(name: string, due: Temporal.Duration): Promise<void> {
    await this.registerActorReminder(name, due, undefined, undefined, name);
  }
}
