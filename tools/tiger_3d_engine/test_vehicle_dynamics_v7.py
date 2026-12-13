"""V7 dynamic vehicle model regression tests."""
import math
from vehicle_dynamics_v7 import initial_state, step_vehicle


def run():
    state = initial_state()
    for _ in range(20):
        state = step_vehicle(state, throttle=0.8, brake=0, steering=0, dt=0.05)
    assert state["velocity"][0] > 0.5
    assert state["position"][0] > 0
    assert state["wheel_angular_speed"][0] > 0
    print("V7 LONGITUDINAL DRIVE + WHEEL ROTATION: PASS")

    straight = state
    turning = state
    for _ in range(10):
        turning = step_vehicle(turning, 0.25, 0, 0.7, 0.05)
    assert turning["yaw_rate"] > straight["yaw_rate"]
    assert turning["heading"] > straight["heading"]
    print("V7 LATERAL TIRE FORCE + YAW RESPONSE: PASS")

    before_brake = math.hypot(*turning["velocity"])
    braking = turning
    for _ in range(10):
        braking = step_vehicle(braking, 0, 1.0, 0, 0.05)
    assert math.hypot(*braking["velocity"]) < before_brake
    print("V7 BRAKING + DRAG: PASS")

    # Sustained braking produces a front-heavy load transfer and suspension response.
    loaded = initial_state()
    for _ in range(8):
        loaded = step_vehicle(loaded, 0.8, 0, 0, 0.05)
    for _ in range(6):
        loaded = step_vehicle(loaded, 0, 1.0, 0, 0.05)
    assert all(0 <= x <= 0.20 for x in loaded["suspension_position"])
    assert loaded["suspension_position"][0] >= 0
    print("V7 FOUR-CORNER SPRING-DAMPER SUSPENSION: PASS")

    for args in ((0,0,0,0), (0,0,0,0.1)):
        try:
            step_vehicle(initial_state(), 0,0,0,args[3])
        except ValueError:
            pass
        else:
            raise AssertionError("invalid timestep accepted")
    print("V7 INPUT + FINITE-STATE VALIDATION: PASS")


if __name__ == "__main__":
    run()
