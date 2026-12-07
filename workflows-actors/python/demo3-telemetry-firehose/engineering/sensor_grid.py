from dapr.actor import ActorId, ActorInterface, ActorProxy, actormethod


# The HullSensor actor lives in the sensor-grid app, not in this one. To call it, this app only
# needs the interface: a copy of the methods it calls, with the names the actor registered them
# under. This app hosts no actors and registers none; the proxy sends each call to the sidecar,
# which finds the sensor-grid app that hosts the HullSensor type.
class HullSensorInterface(ActorInterface):
    @actormethod(name="record_reading")
    async def record_reading(self, hull_temp_c: float) -> dict: ...


# The proxy only names the actor type and the ID. No HullSensor class is needed here.
def hull_sensor(sensor_id: str) -> HullSensorInterface:
    return ActorProxy.create("HullSensor", ActorId(sensor_id), HullSensorInterface)
