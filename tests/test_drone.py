import threading
import time
import unittest
from dataclasses import replace

from pet_server.config import Config
from pet_server.drone import Drone
from pet_server.keys import FlightCheck


class Bridge:
    def __init__(self, paired=True):
        self.paired = paired
        self.lines = []
        self.output = bytearray()
        self.closed = False
        self.fail_writes = False
        self.ignore_ping = False
        self.delay_write = 0
        self.lock = threading.Lock()

    def write(self, data):
        if self.fail_writes:
            raise OSError("USB disconnected")
        if self.delay_write:
            time.sleep(self.delay_write)
        with self.lock:
            self.lines.append((time.monotonic(), data.decode().strip()))
            if data == b"PING\n" and not self.ignore_ping:
                self.output.extend(f"PONG paired={int(self.paired)} mac=02:12:34:ab:cd:ef ready=1\n".encode())
        return len(data)

    @property
    def in_waiting(self):
        with self.lock:
            return len(self.output)

    def read(self, n):
        with self.lock:
            data = bytes(self.output[:n])
            del self.output[:n]
            return data

    def close(self):
        self.closed = True


def wait_for(condition, timeout=1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("condition timed out")


class DroneTests(unittest.TestCase):
    def open(self, config=None, **kwargs):
        bridge = Bridge(**kwargs)
        drone = Drone(transport=bridge, config=config)
        self.addCleanup(drone.close)
        return drone, bridge

    def test_arm_pulse_and_continuous_neutral_stream(self):
        drone, bridge = self.open()
        drone.press_arm()
        commands = [(t, line.split()) for t, line in bridge.lines if line.startswith("S ")]
        high = [t for t, p in commands if p[5] == "1"]
        low = [t for t, p in commands if p[5] == "0" and t > high[-1]]
        self.assertGreaterEqual(len(high), 7)
        self.assertGreaterEqual(high[-1] - high[0], 0.12)
        self.assertGreaterEqual(len(low), 7)
        self.assertTrue(all(p[1:5] == ["0.0000"] * 4 and p[6] == "0" for _, p in commands))
        self.assertTrue(all(b[0] - a[0] < 0.08 for a, b in zip(commands, commands[1:])))

    def test_no_stream_or_arm_before_pairing(self):
        drone, bridge = self.open(paired=False)
        with self.assertRaisesRegex(RuntimeError, "not paired"):
            drone.press_arm()
        time.sleep(0.06)
        self.assertFalse(any(line.startswith("S ") for _, line in bridge.lines))

    def test_serial_disconnect_latches_and_does_not_resume(self):
        drone, bridge = self.open()
        bridge.fail_writes = True
        wait_for(lambda: drone.error is not None)
        bridge.fail_writes = False
        count = len(bridge.lines)
        time.sleep(0.08)
        self.assertEqual(count, len(bridge.lines))
        with self.assertRaises(RuntimeError):
            drone.set()

    def test_bridge_reset_latches(self):
        drone, bridge = self.open()
        bridge.paired = False
        wait_for(lambda: drone.error is not None, 1.2)
        self.assertIn("reset", drone.error)

    def test_heartbeat_timeout(self):
        bridge = Bridge()
        cfg = replace(Config(), ping_interval=0.03, bridge_timeout=0.12)
        drone = Drone(transport=bridge, config=cfg)
        self.addCleanup(drone.close)
        bridge.ignore_ping = True
        wait_for(lambda: drone.error is not None)
        self.assertIn("heartbeat", drone.error)

    def test_sender_stall_does_not_resume(self):
        drone, bridge = self.open()
        wait_for(lambda: any(line.startswith("S ") for _, line in bridge.lines))
        # Simulate a long scheduling pause between packets, rather than a failed write.
        with drone._lock:
            time.sleep(0.13)
        wait_for(lambda: drone.error is not None)
        self.assertIn("stalled", drone.error)

    def test_invalid_axes_never_reach_serial(self):
        drone, _ = self.open()
        for value in (float("nan"), float("inf"), 1.1, "0", True):
            with self.assertRaises(ValueError):
                drone.set(yaw=value)

    def test_emergency_during_arm_does_not_issue_second_toggle(self):
        drone, bridge = self.open()
        flight = FlightCheck(drone)
        flight.request("takeoff")
        wait_for(lambda: any(line.endswith("1 0") for _, line in bridge.lines))
        flight.emergency()
        flight._worker.join(1)
        self.assertFalse(flight._worker.is_alive())
        self.assertIsNotNone(drone.error)
        count = len(bridge.lines)
        time.sleep(0.08)
        self.assertEqual(count, len(bridge.lines))

    def test_shutdown_lands_once(self):
        cfg = replace(Config(), climb_time=0.02, shutdown_wait=0.02)
        bridge = Bridge()
        drone = Drone(transport=bridge, config=cfg)
        self.addCleanup(drone.close)
        flight = FlightCheck(drone)
        flight.request("takeoff")
        wait_for(lambda: flight.busy is None)
        flight.close()
        arm = [line.split()[5] for _, line in bridge.lines if line.startswith("S ")]
        self.assertEqual(sum(x == "1" and (i == 0 or arm[i-1] == "0") for i, x in enumerate(arm)), 2)
        self.assertTrue(bridge.closed)
        self.assertFalse(flight.flying)

    def test_motion_is_rejected_on_ground(self):
        drone, bridge = self.open()
        flight = FlightCheck(drone)
        for action in ("spin", "nod", "left", "right", "hover"):
            with self.assertRaisesRegex(RuntimeError, "take off first"):
                flight.request(action)
        self.assertTrue(all(line.split()[1:5] == ["0.0000"] * 4
                            for _, line in bridge.lines if line.startswith("S ")))
        with self.assertRaises(ValueError):
            flight.request("flip")

    def test_motion_sequences_and_reverse_roll(self):
        cfg = replace(Config(), spin_time=0.12, nod_time=0.12,
                      move_time=0.12, brake_time=0.12, roll_sign=-1)
        drone, bridge = self.open(config=cfg)
        flight = FlightCheck(drone)
        flight.flying = True
        for action, axis, expected in (("spin", 1, [0.5]), ("nod", 2, [-0.6, 0.6]),
                                       ("left", 3, [0.5, -0.3]), ("right", 3, [-0.5, 0.3])):
            start = len(bridge.lines)
            flight.request(action)
            wait_for(lambda: flight.busy is None)
            commands = [line.split() for _, line in bridge.lines[start:] if line.startswith("S ")]
            values = []
            for command in commands:
                value = float(command[axis])
                if value and (not values or value != values[-1]):
                    values.append(value)
                self.assertEqual(command[5:], ["0", "0"])
            self.assertEqual(values, expected)
            self.assertEqual(drone._axes, (0.0,) * 4)

    def test_hover_interrupts_motion_and_busy_rejects_other_motion(self):
        drone, bridge = self.open()
        flight = FlightCheck(drone)
        flight.flying = True
        flight.request("spin")
        wait_for(lambda: any(line.startswith("S 0.5000 ") for _, line in bridge.lines))
        with self.assertRaisesRegex(RuntimeError, "busy"):
            flight.request("nod")
        flight.request("hover")
        wait_for(lambda: flight.busy is None, 0.5)
        self.assertEqual(drone._axes, (0.0,) * 4)
        self.assertIsNone(drone.error)

    def test_land_interrupts_motion_and_cannot_be_replaced_by_hover(self):
        cfg = replace(Config(), arm_hold=0.12, arm_release=0.12)
        drone, bridge = self.open(config=cfg)
        flight = FlightCheck(drone)
        flight.flying = True
        flight.request("spin")
        wait_for(lambda: any(line.startswith("S 0.5000 ") for _, line in bridge.lines))
        flight.request("land")
        try:
            flight.request("hover")
        except RuntimeError:
            pass  # Worker may have already entered the ARM pulse.
        wait_for(lambda: flight.busy is None)
        self.assertFalse(flight.flying)
        arms = [line.split()[5] for _, line in bridge.lines if line.startswith("S ")]
        self.assertEqual(sum(v == "1" and (i == 0 or arms[i-1] == "0") for i, v in enumerate(arms)), 1)

    def test_emergency_interrupts_motion_and_never_resumes(self):
        drone, bridge = self.open()
        flight = FlightCheck(drone)
        flight.flying = True
        flight.request("spin")
        wait_for(lambda: any(line.startswith("S 0.5000 ") for _, line in bridge.lines))
        flight.request("estop")
        flight._worker.join(0.5)
        self.assertFalse(flight._worker.is_alive())
        count = len(bridge.lines)
        time.sleep(0.08)
        self.assertEqual(count, len(bridge.lines))
        self.assertEqual(drone._axes, (0.0,) * 4)
        with self.assertRaises(RuntimeError):
            flight.request("spin")

    def test_quit_during_motion_sends_land_once(self):
        cfg = replace(Config(), arm_hold=0.12, arm_release=0.12, shutdown_wait=0.02)
        drone, bridge = self.open(config=cfg)
        flight = FlightCheck(drone)
        flight.flying = True
        flight.request("spin")
        wait_for(lambda: any(line.startswith("S 0.5000 ") for _, line in bridge.lines))
        flight.close()
        self.assertTrue(bridge.closed)
        self.assertFalse(flight.flying)
        arms = [line.split()[5] for _, line in bridge.lines if line.startswith("S ")]
        self.assertEqual(sum(v == "1" and (i == 0 or arms[i-1] == "0") for i, v in enumerate(arms)), 1)


if __name__ == "__main__":
    unittest.main()
