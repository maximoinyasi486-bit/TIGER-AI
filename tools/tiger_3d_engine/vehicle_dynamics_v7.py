"""TIGER 3D Engine V7: deterministic 3-DOF vehicle dynamics + 4-corner suspension.

This is a lightweight real-time vehicle model, not a full 3D rigid-body solver.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import math


@dataclass(frozen=True)
class VehicleParameters:
    mass: float = 1600.0
    yaw_inertia: float = 2800.0
    front_axle: float = 1.15
    rear_axle: float = 1.55
    track_width: float = 1.60
    cg_height: float = 0.55
    wheel_radius: float = 0.33
    max_steer_angle: float = 0.55
    max_drive_force: float = 6200.0
    max_brake_force: float = 12500.0
    front_cornering_stiffness: float = 68000.0
    rear_cornering_stiffness: float = 72000.0
    tire_friction: float = 0.95
    drag_coefficient: float = 0.42
    rolling_resistance: float = 180.0
    suspension_stiffness: float = 28000.0
    suspension_damping: float = 3200.0
    suspension_max_travel: float = 0.20

    @property
    def wheelbase(self):
        return self.front_axle + self.rear_axle


def _clamp(value, low, high):
    return max(low, min(high, value))


def initial_state():
    return {
        "position":[0.0, 0.0], "heading":0.0,
        "velocity":[0.0, 0.0], "yaw_rate":0.0,
        "wheel_angular_speed":[0.0, 0.0, 0.0, 0.0],
        "suspension_position":[0.0, 0.0, 0.0, 0.0],
        "suspension_velocity":[0.0, 0.0, 0.0, 0.0],
        "steering_angle":0.0, "last_acceleration":[0.0, 0.0]
    }


def _finite_state(state):
    keys = ("position","velocity","wheel_angular_speed",
            "suspension_position","suspension_velocity","last_acceleration")
    return all(math.isfinite(float(x)) for key in keys for x in state[key]) and math.isfinite(
        float(state["heading"])) and math.isfinite(float(state["yaw_rate"]))


def step_vehicle(state, throttle, brake, steering, dt,
                 params=VehicleParameters()):
    """Advance body planar dynamics and four spring-damper wheel suspensions."""
    if not 0 < dt <= 0.05:
        raise ValueError("dt must be in (0, 0.05] seconds")
    if params.mass <= 0 or params.yaw_inertia <= 0 or params.wheel_radius <= 0:
        raise ValueError("invalid vehicle mass, inertia, or wheel radius")
    if params.wheelbase <= 0 or params.suspension_stiffness <= 0:
        raise ValueError("invalid chassis or suspension parameters")
    if not _finite_state(state):
        raise ValueError("vehicle state contains non-finite values")
    throttle = _clamp(float(throttle), 0.0, 1.0)
    brake = _clamp(float(brake), 0.0, 1.0)
    steering = _clamp(float(steering), -1.0, 1.0)

    vx, vy = map(float, state["velocity"])
    yaw_rate = float(state["yaw_rate"])
    steer_angle = steering * params.max_steer_angle
    lf, lr = params.front_axle, params.rear_axle
    speed = math.hypot(vx, vy)

    # Front axle lateral slip and force in the steered wheel frame.
    front_vy = vy + yaw_rate * lf
    front_long = vx * math.cos(steer_angle) + front_vy * math.sin(steer_angle)
    front_lat = -vx * math.sin(steer_angle) + front_vy * math.cos(steer_angle)
    front_slip = math.atan2(front_lat, max(abs(front_long), 0.75))
    front_load = params.mass * 9.81 * lr / params.wheelbase
    rear_load = params.mass * 9.81 * lf / params.wheelbase
    front_fy_wheel = _clamp(-params.front_cornering_stiffness * front_slip,
                            -params.tire_friction * front_load,
                            params.tire_friction * front_load)
    front_fx_body = -front_fy_wheel * math.sin(steer_angle)
    front_fy_body = front_fy_wheel * math.cos(steer_angle)

    # Rear drive/braking and lateral tire force with a friction-circle limit.
    rear_vy = vy - yaw_rate * lr
    rear_slip = math.atan2(rear_vy, max(abs(vx), 0.75))
    rear_fy = -params.rear_cornering_stiffness * rear_slip
    drive_force = throttle * params.max_drive_force
    brake_force = brake * params.max_brake_force
    if abs(vx) > 0.05:
        brake_force *= math.copysign(1.0, vx)
    else:
        brake_force = math.copysign(min(brake_force, abs(drive_force)), drive_force)
    resistance = params.rolling_resistance * (1.0 if vx > 0 else -1.0 if vx < 0 else 0.0)
    drag = params.drag_coefficient * vx * abs(vx)
    rear_fx = drive_force - brake_force - resistance - drag
    rear_limit = params.tire_friction * rear_load
    if abs(rear_fx) > rear_limit:
        rear_fx = math.copysign(rear_limit, rear_fx)
    rear_fy_limit = math.sqrt(max(0.0, rear_limit**2 - rear_fx**2))
    rear_fy = _clamp(rear_fy, -rear_fy_limit, rear_fy_limit)

    force_x = front_fx_body + rear_fx
    force_y = front_fy_body + rear_fy
    moment_z = lf * front_fy_body - lr * rear_fy
    ax = force_x / params.mass + vy * yaw_rate
    ay = force_y / params.mass - vx * yaw_rate
    yaw_accel = moment_z / params.yaw_inertia

    new_vx = vx + ax * dt
    new_vy = vy + ay * dt
    if brake > 0 and abs(vx) < 0.05 and throttle == 0:
        new_vx = 0.0
        new_vy *= max(0.0, 1.0 - 8.0 * dt)
    new_yaw_rate = yaw_rate + yaw_accel * dt
    heading = float(state["heading"]) + new_yaw_rate * dt
    c, s = math.cos(heading), math.sin(heading)
    world_vx = new_vx * c - new_vy * s
    world_vz = new_vx * s + new_vy * c
    px, pz = map(float, state["position"])
    position = [px + world_vx * dt, pz + world_vz * dt]

    # Four independent spring-damper corners: FL, FR, RL, RR.
    # Longitudinal/lateral load transfer changes each wheel's equilibrium load.
    height = params.cg_height
    front_transfer = -params.mass * ax * height / (params.wheelbase * 2.0)
    side_transfer = -params.mass * ay * height / (params.track_width * 2.0)
    front_static = params.mass * 9.81 * lr / params.wheelbase / 2.0
    rear_static = params.mass * 9.81 * lf / params.wheelbase / 2.0
    loads = [front_static + front_transfer + side_transfer,
             front_static + front_transfer - side_transfer,
             rear_static - front_transfer + side_transfer,
             rear_static - front_transfer - side_transfer]
    old_pos = list(state["suspension_position"])
    old_vel = list(state["suspension_velocity"])
    suspension_pos, suspension_vel = [], []
    corner_mass = params.mass / 4.0
    for i, load in enumerate(loads):
        target = _clamp(max(0.0, load) / params.suspension_stiffness,
                        0.0, params.suspension_max_travel)
        acceleration = (target - old_pos[i]) * params.suspension_stiffness / corner_mass
        acceleration -= params.suspension_damping * old_vel[i] / corner_mass
        velocity = old_vel[i] + acceleration * dt
        travel = _clamp(old_pos[i] + velocity * dt, 0.0,
                        params.suspension_max_travel)
        if travel in (0.0, params.suspension_max_travel):
            velocity = 0.0
        suspension_pos.append(travel)
        suspension_vel.append(velocity)

    average_wheel_speed = new_vx / params.wheel_radius
    wheels = [average_wheel_speed] * 4
    result = {
        "position":position, "heading":heading,
        "velocity":[new_vx,new_vy], "yaw_rate":new_yaw_rate,
        "wheel_angular_speed":wheels,
        "suspension_position":suspension_pos,
        "suspension_velocity":suspension_vel,
        "steering_angle":steer_angle,
        "last_acceleration":[ax,ay]
    }
    if not _finite_state(result):
        raise ArithmeticError("vehicle simulation became non-finite")
    return result
