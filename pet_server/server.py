"""HTTP action tool for PineaCam O5 Harness. Does not start flight on launch."""
import argparse
import hmac
import json
import os
import signal
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .actions import FlightCheck
from .config import Config, GENTLE_MOTIONS
from .drone import Drone

EMOTIONS = ("happy", "sad", "angry", "afraid", "calm", "unknown")


class Service:
    def __init__(self, flight, token):
        self.flight = flight
        self.token = token
        self.last_observation = None
        self.stopping = False
        self.lock = threading.RLock()

    def state(self):
        flight = self.flight
        with flight._lock:
            return {"paired": flight.drone.paired, "flying": flight.flying,
                    "busy": flight.busy, "error": flight.drone.error,
                    "dry_run": flight.drone.dry_run,
                    "state_source": "commanded_not_telemetry",
                    "last_observation": self.last_observation}

    def action(self, body):
        if not isinstance(body, dict) or set(body) - {"name", "emotion", "evidence"}:
            raise ValueError("expected name, optional emotion and evidence only")
        name = body.get("name")
        emotion = body.get("emotion", "unknown")
        evidence = body.get("evidence", "")
        if not isinstance(name, str) or name not in FlightCheck.NAMES | {"none"}:
            raise ValueError("unknown or disabled action")
        if not isinstance(emotion, str) or emotion not in EMOTIONS:
            raise ValueError("invalid emotion")
        if not isinstance(evidence, str) or len(evidence) > 200:
            raise ValueError("evidence must be text of at most 200 characters")
        with self.lock:
            if self.stopping:
                raise RuntimeError("server is shutting down")
            if name != "none":
                self.flight.request(name)
            self.last_observation = {"emotion": emotion, "evidence": evidence,
                                     "received_at": time.time()}
            return {"ok": True, "name": name,
                    "status": "observed" if name == "none" else "accepted_not_verified_complete",
                    "state": self.state()}

    def close(self):
        with self.lock:
            self.stopping = True
        self.flight.close()


def make_server(address, service):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied.encode(), ("Bearer " + service.token).encode()):
                self.reply(401, {"ok": False, "error": "unauthorized"})
                return False
            return True

        def do_GET(self):
            if not self.authorized():
                return
            if self.path != "/state":
                self.reply(404, {"ok": False, "error": "not found"})
                return
            self.reply(200, service.state())

        def do_POST(self):
            if not self.authorized():
                return
            if self.path not in ("/action", "/state"):
                self.reply(404, {"ok": False, "error": "not found"})
                return
            try:
                if self.headers.get("Transfer-Encoding"):
                    raise ValueError("chunked requests are unsupported")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    raise ValueError("JSON body must be 1..4096 bytes")
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError("incomplete body")
                body = json.loads(raw)
                if self.path == "/state":
                    if body != {}:
                        raise ValueError("state takes an empty JSON object")
                    result = service.state()
                else:
                    result = service.action(body)
                self.reply(200, result)
            except (ValueError, UnicodeError) as exc:
                self.reply(400, {"ok": False, "error": str(exc)})
            except RuntimeError as exc:
                self.reply(409, {"ok": False, "error": str(exc), "state": service.state()})
            except (OSError, TimeoutError):
                self.close_connection = True

        def log_message(self, fmt, *args):
            # Bodies and Authorization headers may contain personal or secret data.
            pass

    server = ThreadingHTTPServer(address, Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--http-port", default=8765, type=int)
    parser.add_argument("--port", help="bridge serial port")
    parser.add_argument("--mac")
    parser.add_argument("--token-file", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--gentle", action="store_true")
    parser.add_argument("--reverse-roll", action="store_true")
    parser.add_argument("--confirm-grounded", action="store_true")
    args = parser.parse_args()
    token = args.token_file.read_text().strip() if args.token_file else os.environ.get("PET_TOKEN", "")
    if not token or any(c.isspace() for c in token) or not token.isascii():
        parser.error("provide an ASCII token via --token-file or PET_TOKEN")
    if not args.dry_run and not args.confirm_grounded:
        parser.error("real hardware requires --confirm-grounded after fresh aircraft power-on")
    config = Config(roll_sign=-1 if args.reverse_roll else 1)
    if args.gentle:
        config = replace(config, **GENTLE_MOTIONS)
    # Bind before opening the bridge, so port collisions cannot affect an aircraft.
    service = Service(None, token)
    server = make_server((args.host, args.http_port), service)
    try:
        drone = Drone(args.port, dry_run=args.dry_run, mac=args.mac, config=config)
        service.flight = FlightCheck(drone)
        def stop(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        print(f"{'DRY RUN' if args.dry_run else 'REAL HARDWARE'} HTTP {args.host}:{args.http_port}; no action on startup", flush=True)
        server.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if service.flight is not None:
            service.close()


if __name__ == "__main__":
    main()
