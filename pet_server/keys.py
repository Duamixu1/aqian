"""Keyboard action tests: python -m pet_server.keys --dry-run."""
import argparse
import os
import sys
import time
from dataclasses import replace

from .drone import Drone
from .actions import FlightCheck
from .config import Config, GENTLE_MOTIONS


def main():
    parser = argparse.ArgumentParser(description="StampFly keyboard action tests")
    parser.add_argument("--port")
    parser.add_argument("--mac", help="manual aircraft MAC (optional)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--gentle", action="store_true", help="short, reduced-amplitude motions for first tests")
    parser.add_argument("--reverse-roll", action="store_true", help="reverse physical left/right after calibration")
    parser.add_argument("--confirm-grounded", action="store_true", help="aircraft freshly powered on and grounded")
    args = parser.parse_args()
    if not args.dry_run and not args.confirm_grounded:
        parser.error("real flight requires --confirm-grounded after confirming fresh aircraft power-on")
    if not sys.stdin.isatty():
        parser.error("keyboard control requires an interactive terminal")
    config = Config(roll_sign=-1 if args.reverse_roll else 1)
    if args.gentle:
        config = replace(config, **GENTLE_MOTIONS)
    if os.name == 'nt':
        import msvcrt
        original = None
        def read_key():
            if not msvcrt.kbhit():
                time.sleep(0.1)
                return None
            char = msvcrt.getwch()
            if char in ('\x00', '\xe0'):
                msvcrt.getwch()
                return None
            return char
    else:
        import select
        import termios
        import tty
        original = termios.tcgetattr(sys.stdin)
        def read_key():
            if select.select([sys.stdin], [], [], 0.1)[0]:
                return sys.stdin.read(1)
            return None
    drone = Drone(args.port, dry_run=args.dry_run, mac=args.mac, config=config)
    flight = FlightCheck(drone)
    print("DRY RUN — no radio control" if args.dry_run else "REAL HARDWARE — flight state is inferred, not telemetry")
    print("t takeoff | l land | s spin | a/d left/right | n nod | h hover | SPACE emergency | q quit")
    print("SPACE stops stream; restart after landing. State is inferred; wait for actual landing before takeoff.")
    if args.gentle:
        print("GENTLE: spin is a short turn (~45 degrees nominal), not a full circle; translation/nod are reduced.")
    bindings = {"t": "takeoff", "l": "land", "s": "spin", "a": "left", "d": "right", "n": "nod", "h": "hover"}
    try:
        if original is not None:
            tty.setcbreak(sys.stdin.fileno())
        while True:
            if drone.error:
                raise RuntimeError(drone.error)
            key = read_key()
            if key is None:
                continue
            if key == "\x03":
                raise KeyboardInterrupt
            if key in ("q", ""):
                break
            try:
                if key == " ":
                    flight.emergency()
                elif key in bindings:
                    flight.request(bindings[key])
            except RuntimeError as exc:
                print(f"\r{exc}", flush=True)
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        print(f"\rFAILSAFE: {exc}", flush=True)
    finally:
        try:
            if original is not None:
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, original)
        finally:
            flight.close()


if __name__ == "__main__":
    main()
