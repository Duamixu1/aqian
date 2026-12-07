import threading
import time


class FlightCheck:
    """One action at a time. Land/hover interrupt motion; emergency cuts the stream."""

    NAMES = {"takeoff", "land", "estop", "spin", "nod", "left", "right", "hover"}

    def __init__(self, drone):
        self.drone = drone
        self.flying = False  # Commanded state only; no flight telemetry yet.
        self.busy = None
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._pending = None
        self._worker = None

    def request(self, action):
        if action not in self.NAMES:
            raise ValueError("unknown action: " + str(action))
        if action == "estop":
            self.emergency()
            return
        with self._lock:
            self.drone.check()
            if self.busy:
                if action == "land" and self.busy == "takeoff":
                    self.emergency()
                    return
                if self.busy == "land" and action == "land":
                    return  # Never queue a second ARM toggle while landing.
                if self.busy not in ("takeoff", "land") and action in ("land", "hover"):
                    # A later hover must never replace an already requested landing.
                    if self._pending != "land":
                        self._pending = action
                    self._cancel.set()
                    return
                raise RuntimeError("busy: " + self.busy)
            if action == "takeoff" and self.flying:
                return
            if action == "land" and not self.flying:
                return
            if action != "takeoff" and not self.flying:
                raise RuntimeError("take off first; motion is disabled on the ground")
            self._cancel.clear()
            self._pending = None
            self.busy = action
            self._worker = threading.Thread(target=self._perform, args=(action,), daemon=True)
            self._worker.start()

    def request_sequence(self, name, steps):
        from .skills import validate_skill
        steps = validate_skill(name, steps)
        cfg = self.drone.config
        durations = {'spin': cfg.spin_time, 'nod': 2 * cfg.nod_time,
                     'left': cfg.move_time + cfg.brake_time,
                     'right': cfg.move_time + cfg.brake_time, 'hover': 0}
        if sum(durations[step] + 0.15 for step in steps) > 20:
            raise ValueError('skill exceeds the 20-second motion budget')
        with self._lock:
            self.drone.check()
            if self.busy:
                raise RuntimeError('busy: ' + self.busy)
            if not self.flying:
                raise RuntimeError('take off first; skills are disabled on the ground')
            self._cancel.clear()
            self._pending = None
            self.busy = 'skill:' + name
            self._worker = threading.Thread(target=self._perform_sequence, args=(steps,), daemon=True)
            self._worker.start()

    def _perform_sequence(self, steps):
        try:
            for step in steps:
                if self._cancel.is_set():
                    break
                self._execute(step)
                self.drone.check()
                if self._cancel.wait(0.15):
                    break
        except Exception as exc:
            self.drone.fail_safe(exc)
            self.drone.neutral()
            with self._lock:
                self.busy = None
                self._pending = None
            return
        with self._lock:
            pending, self._pending = self._pending, None
            if pending:
                self._cancel.clear()
                self.busy = pending
            else:
                self.busy = None
        if pending:
            self._perform(pending)

    def _execute(self, action):
        cfg = self.drone.config
        print(f"\r{action}: start", flush=True)
        if action == "takeoff":
            # Mark uncertain takeoff as airborne before raising ARM, for safe shutdown.
            self.flying = True
            self.drone.press_arm()
            self.drone.wait(cfg.climb_time)
        elif action == "land":
            self.drone.neutral()
            self.drone.press_arm()
            self.flying = False
        else:
            if action == "spin":
                segments = [({"yaw": cfg.spin_yaw}, cfg.spin_time)]
            elif action == "nod":
                segments = [({"thr": -cfg.nod_throttle}, cfg.nod_time),
                            ({"thr": cfg.nod_throttle}, cfg.nod_time)]
            elif action in ("left", "right"):
                sign = (-1 if action == "left" else 1) * cfg.roll_sign
                segments = [({"roll": sign * cfg.move_roll}, cfg.move_time),
                            ({"roll": -sign * cfg.brake_roll}, cfg.brake_time)]
            else:
                segments = []  # hover
            try:
                for axes, duration in segments:
                    if self._cancel.is_set():
                        break
                    self.drone.set(**axes)
                    end = time.monotonic() + duration
                    while not self._cancel.wait(min(0.01, max(0, end - time.monotonic()))):
                        self.drone.check()
                        if time.monotonic() >= end:
                            break
                    if self._cancel.is_set():
                        break
            finally:
                self.drone.neutral()
        print(f"\r{action}: {'interrupted' if self._cancel.is_set() else 'complete'} (commanded state)", flush=True)

    def _perform(self, action):
        while True:
            try:
                self._execute(action)
                self.drone.check()
            except Exception as exc:
                self.drone.fail_safe(exc)
                self.drone.neutral()
                print(f"\rFAILSAFE: {exc}", flush=True)
                with self._lock:
                    self.busy = None
                    self._pending = None
                return
            with self._lock:
                if self._pending:
                    action = self._pending
                    self._pending = None
                    self._cancel.clear()
                    self.busy = action
                else:
                    self.busy = None
                    return

    def emergency(self):
        # ARM is a toggle: when flight state is uncertain, another pulse can take off.
        with self._lock:
            self.drone.fail_safe("emergency: stopped stream; restart only after landing")
            self._pending = None
            self._cancel.set()

    def close(self):
        with self._lock:
            if self.busy in ("takeoff", "land") or self.drone.error:
                self.emergency()
            elif self.flying:
                self.request("land")
        if self._worker:
            self._worker.join(timeout=self.drone.config.arm_hold + self.drone.config.arm_release + 0.5)
        if self._worker and self._worker.is_alive():
            self.emergency()
        time.sleep(self.drone.config.shutdown_wait)
        self.drone.close()
