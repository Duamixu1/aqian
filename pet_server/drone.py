import math
import re
import threading
import time

from .config import Config


class Drone:
    """50 Hz serial transport. A transport fault is latched until process restart."""

    def __init__(self, port=None, *, dry_run=False, mac=None, config=None, transport=None):
        self.config = config or Config()
        self.dry_run = dry_run
        self._lock = threading.RLock()
        self._pulse_lock = threading.Lock()
        self._stop = threading.Event()
        self._axes = (0.0,) * 4
        self._arm = 0
        self.error = None
        self.paired = dry_run
        self._last_pong = time.monotonic()
        self._rx = bytearray()
        self.serial = transport
        if mac and not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", mac):
            raise ValueError("invalid MAC address")
        if not dry_run:
            if self.serial is None:
                if not port:
                    raise ValueError("--port is required for real hardware")
                import serial
                self.serial = serial.Serial(port, self.config.baudrate, timeout=0, write_timeout=0.05)
            try:
                # Opening native USB can reset the bridge. Never send ARM during startup.
                deadline = time.monotonic() + 5
                pong = False
                next_ping = 0
                while time.monotonic() < deadline:
                    if time.monotonic() >= next_ping:
                        if mac:
                            self._write("MAC " + mac)
                        self._write("PING")
                        next_ping = time.monotonic() + 0.25
                    for line in self._read_lines():
                        pong |= self._receive(line)
                    if pong:
                        break
                    time.sleep(0.01)
                if not pong:
                    raise RuntimeError("bridge did not answer PING within 5 seconds")
            except BaseException:
                self.serial.close()
                raise
        self._thread = threading.Thread(target=self._run, name="stampfly-50hz", daemon=True)
        self._thread.start()

    def _write(self, line):
        data = (line + "\n").encode("ascii")
        if self.serial.write(data) != len(data):
            raise OSError("short serial write")

    def _read_lines(self):
        self._rx.extend(self.serial.read(min(self.serial.in_waiting, 4096)))
        if len(self._rx) > 8192:
            raise OSError("bridge output exceeded line limit")
        lines = []
        while b"\n" in self._rx:
            line, _, rest = self._rx.partition(b"\n")
            self._rx = bytearray(rest)
            lines.append(line.decode("ascii", errors="replace").strip())
        return lines

    def _receive(self, line):
        if line.startswith("ERR "):
            raise OSError(line)
        if line.startswith("PONG "):
            fields = dict(part.split("=", 1) for part in line.split()[1:] if "=" in part)
            if fields.get("paired") not in ("0", "1") or fields.get("ready") != "1":
                raise OSError("invalid or unready bridge PONG: " + line)
            paired = fields["paired"] == "1"
            if self.paired and not paired:
                raise OSError("bridge reset or lost pairing")
            self.paired = paired
            self._last_pong = time.monotonic()
            return True
        if line.startswith("PAIRED "):
            print(line, flush=True)
        return False

    def fail_safe(self, reason):
        with self._lock:
            if self.error is None:
                self.error = str(reason)
            self._axes = (0.0,) * 4
            self._arm = 0
            self._stop.set()

    def _run(self):
        cfg = self.config
        deadline = time.monotonic()
        last_sent = None
        next_ping = 0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if last_sent is not None and now - last_sent > cfg.max_send_gap:
                    raise OSError("50 Hz sender stalled; refusing to resume control")
                if not self.dry_run:
                    for line in self._read_lines():
                        self._receive(line)
                    if now - self._last_pong > cfg.bridge_timeout:
                        raise OSError("bridge heartbeat lost")
                    if now >= next_ping:
                        self._write("PING")
                        next_ping = now + cfg.ping_interval
                with self._lock:
                    if self._stop.is_set():
                        break
                    if self.paired:
                        if last_sent is not None and time.monotonic() - last_sent > cfg.max_send_gap:
                            raise OSError("50 Hz sender stalled; refusing to resume control")
                        axes = " ".join(f"{v:.4f}" for v in self._axes)
                        if not self.dry_run:
                            self._write(f"S {axes} {self._arm} 0")
                        last_sent = time.monotonic()
                deadline = max(deadline + cfg.send_interval, time.monotonic())
                self._stop.wait(max(0, deadline - time.monotonic()))
        except Exception as exc:
            self.fail_safe(exc)

    def check(self):
        if self.error:
            raise RuntimeError(self.error)
        if self._stop.is_set():
            raise RuntimeError("transport is closed")
        if not self.paired:
            raise RuntimeError("not paired: power on StampFly after the bridge")

    def set(self, yaw=0.0, thr=0.0, roll=0.0, pitch=0.0):
        axes = (yaw, thr, roll, pitch)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or
               not math.isfinite(v) or abs(v) > 1 for v in axes):
            raise ValueError("axes must be finite numbers in [-1, 1]")
        with self._lock:
            self.check()
            self._axes = axes

    def neutral(self):
        with self._lock:
            self._axes = (0.0,) * 4

    def wait(self, seconds):
        if self._stop.wait(seconds):
            self.check()

    def press_arm(self):
        with self._pulse_lock:
            with self._lock:
                self.check()
                self._axes = (0.0,) * 4
                self._arm = 1
            try:
                self.wait(self.config.arm_hold)
            finally:
                with self._lock:
                    self._arm = 0
            self.wait(self.config.arm_release)

    def close(self):
        self._stop.set()
        self._thread.join(timeout=1)
        if self.serial is not None:
            self.serial.close()
