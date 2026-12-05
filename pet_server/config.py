from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    baudrate: int = 115200
    send_interval: float = 0.02
    max_send_gap: float = 0.08
    ping_interval: float = 0.5
    bridge_timeout: float = 1.5
    arm_hold: float = 0.2
    arm_release: float = 0.2
    climb_time: float = 3.0
    shutdown_wait: float = 1.0
    spin_yaw: float = 0.5
    spin_time: float = 2.0
    nod_throttle: float = 0.6
    nod_time: float = 0.4
    move_roll: float = 0.5
    move_time: float = 0.4
    brake_roll: float = 0.3
    brake_time: float = 0.2
    roll_sign: int = 1


GENTLE_MOTIONS = dict(spin_yaw=0.25, spin_time=0.5,
                      move_roll=0.2, move_time=0.2, brake_roll=0.15, brake_time=0.15,
                      nod_throttle=0.35, nod_time=0.2)
