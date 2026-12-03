import { ActorId, ActorProxyBuilder, DaprClient } from "@dapr/dapr";

// What HullSensor.recordReading answers. `lastReading` is null for a sensor that never reported.
export interface SensorView {
  sensorId: string;
  lastReading: number | null;
  readings: number;
}

// The contract of the HullSensor actor, cut down to the one method this app calls. The actor
// itself lives in the sensor-grid app, not in this one.
export interface HullSensorApi {
  recordReading(hullTempC: number): Promise<SensorView>;
}

// A stand-in for the HullSensor class of sensor-grid. ActorProxyBuilder wants a class and only
// reads its name: that name is the actor type the call goes to. This app hosts no actors and
// registers none, so the methods are never called here.
class HullSensor implements HullSensorApi {
  recordReading(_hullTempC: number): Promise<SensorView> {
    throw new Error("HullSensor runs in sensor-grid");
  }
}

// The client talks to this app's own sidecar, which finds the sensor-grid app that hosts the
// HullSensor type.
const sensors = new ActorProxyBuilder<HullSensorApi>(
  HullSensor,
  new DaprClient({ daprHost: "127.0.0.1", daprPort: "3530" }),
);

// The proxy only names the actor type and the ID.
export const hullSensor = (sensorId: string): HullSensorApi => sensors.build(new ActorId(sensorId));
