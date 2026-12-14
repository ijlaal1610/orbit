import pytest
from orbit.mount import MountSafetyError,MountSimulator,angular_separation_deg,azimuth_elevation_to_vector

class FakeClock:
    def __init__(self): self.value=0.0
    def __call__(self): return self.value
    def advance(self,seconds): self.value+=seconds

def test_mount_starts_simulated_and_disconnected():
    s=MountSimulator().status()
    assert s["mode"]=="simulation" and s["hardware_connected"] is False and s["state"]=="idle"

def test_slew_rates_and_eta():
    c=FakeClock(); m=MountSimulator(clock=c,azimuth_rate_dps=10,elevation_rate_dps=5)
    assert m.move(30,20)["estimated_seconds_remaining"]==4
    c.advance(2); assert m.status()["position"]=={"azimuth_deg":20,"elevation_deg":10}
    c.advance(2); assert m.status()["state"]=="idle"
    assert m.status()["position"]=={"azimuth_deg":30,"elevation_deg":20}

def test_shortest_azimuth_path_wraps_through_zero():
    c=FakeClock(); m=MountSimulator(clock=c,azimuth_rate_dps=10)
    m.move(350,0); c.advance(1); m.move(10,0)
    assert m.status()["estimated_seconds_remaining"]==2
    c.advance(1); assert m.status()["position"]["azimuth_deg"]==0
    c.advance(1); assert m.status()["position"]["azimuth_deg"]==10

@pytest.mark.parametrize("az,el",[(-1,0),(361,0),(0,-.1),(0,90.1),(float("nan"),10),(float("inf"),10),(True,5)])
def test_invalid_targets_rejected(az,el):
    with pytest.raises(MountSafetyError): MountSimulator().move(az,el)

def test_emergency_stop_latches_until_reset():
    c=FakeClock(); m=MountSimulator(clock=c); m.move(90,45); c.advance(3)
    stopped=m.stop(emergency=True)
    assert stopped["state"]=="emergency_stopped" and stopped["emergency_stop"]
    with pytest.raises(MountSafetyError,match="latched"): m.move(180,30)
    assert m.reset_emergency_stop()["emergency_stop"] is False
    assert m.move(180,30)["state"]=="moving"

def test_regular_stop_halts_without_latching_estop():
    c=FakeClock(); m=MountSimulator(clock=c); m.move(90,45); c.advance(2)
    s=m.stop()
    assert s["state"]=="stopped" and s["target"]==s["position"]
    assert m.move(120,20)["state"]=="moving"

def test_horizontal_coordinate_transform():
    assert azimuth_elevation_to_vector(0,0)==pytest.approx((0,1,0))
    assert azimuth_elevation_to_vector(90,0)==pytest.approx((1,0,0))
    assert azimuth_elevation_to_vector(0,90)==pytest.approx((0,0,1))
    assert angular_separation_deg(0,0,90,0)==pytest.approx(90)

def test_environment_configuration(monkeypatch):
    monkeypatch.setenv("ORBIT_MOUNT_ELEVATION_MIN_DEG","5"); monkeypatch.setenv("ORBIT_MOUNT_ELEVATION_MAX_DEG","85")
    monkeypatch.setenv("ORBIT_MOUNT_AZIMUTH_RATE_DPS","8"); monkeypatch.setenv("ORBIT_MOUNT_ELEVATION_RATE_DPS","4")
    s=MountSimulator.from_env().status()
    assert s["limits"]["elevation_min_deg"]==5 and s["limits"]["elevation_max_deg"]==85
    assert s["rates"]["azimuth_deg_per_second"]==8 and s["rates"]["elevation_deg_per_second"]==4


def test_configured_minimum_elevation_is_the_initial_position(monkeypatch):
    monkeypatch.setenv("ORBIT_MOUNT_ELEVATION_MIN_DEG","7")
    monkeypatch.setenv("ORBIT_MOUNT_ELEVATION_MAX_DEG","82")
    status=MountSimulator.from_env().status()
    assert status["position"]["elevation_deg"]==7
    assert status["target"]["elevation_deg"]==7
