"""Authenticated local control service. No flight is started on service launch."""
import argparse
import hmac
import json
import os
import re
import signal
import threading
import time
from collections import deque
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .actions import FlightCheck
from .config import Config, GENTLE_MOTIONS
from .drone import Drone
from .skills import SkillStore

EMOTIONS = ('happy', 'sad', 'angry', 'afraid', 'calm', 'unknown')
SESSION = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
STATIC = Path(__file__).with_name('web')


def fields(body, allowed, required=()):
    if not isinstance(body, dict) or set(body) - set(allowed) or set(required) - set(body):
        raise ValueError('invalid request fields')


def session_id(value):
    if not isinstance(value, str) or not SESSION.fullmatch(value):
        raise ValueError('invalid control session')
    return value


class Service:
    HEARTBEAT_TIMEOUT = 3.0

    def __init__(self, flight, token, *, voice_watchdog=False, skills=None, clock=None):
        self.flight = flight
        self.token = token
        self.voice_watchdog = voice_watchdog
        self.skills = skills if skills is not None else SkillStore()
        self.clock = clock or time.monotonic
        self.last_observation = None
        self.last_interaction = None
        self.stopping = False
        self.lock = threading.RLock()
        self.voice_session = self.manual_session = None
        self.voice_seen = self.manual_seen = 0.0
        self.events = deque(maxlen=100)
        self.event_id = 0
        self._stop = threading.Event()
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    def event(self, kind, **values):
        with self.lock:
            self.event_id += 1
            self.events.append(dict(id=self.event_id, time=time.time(), kind=kind, **values))

    def _watch(self):
        while not self._stop.wait(0.1):
            self.check_watchdog()

    def _halt(self, reason):
        self.flight.drone.fail_safe(reason)
        self.flight.emergency()
        self.voice_session = self.manual_session = None
        self.event('fault', reason=reason)

    def check_watchdog(self):
        with self.lock:
            if self.stopping or self.flight is None:
                return
            if self.manual_session and self.clock() - self.manual_seen >= self.HEARTBEAT_TIMEOUT:
                self._halt('manual heartbeat timeout; restart only after landing')
            elif (not self.manual_session and self.voice_watchdog and self.voice_session and
                  self.clock() - self.voice_seen >= self.HEARTBEAT_TIMEOUT):
                self._halt('voice heartbeat timeout; restart only after landing')

    def state(self):
        with self.lock, self.flight._lock:
            flight = self.flight
            return {'paired': flight.drone.paired, 'flying': flight.flying,
                    'busy': flight.busy, 'error': flight.drone.error,
                    'dry_run': flight.drone.dry_run, 'state_source': 'commanded_not_telemetry',
                    'voice_watchdog': self.voice_watchdog,
                    'control_owner': 'manual' if self.manual_session else 'voice' if self.voice_session else 'none',
                    'voice_ready': bool(self.voice_session and self.clock() - self.voice_seen < self.HEARTBEAT_TIMEOUT),
                    'last_observation': self.last_observation,
                    'last_interaction': self.last_interaction}

    def heartbeat(self, body):
        fields(body, ('session', 'connected', 'mode'), ('session', 'connected'))
        owner = session_id(body['session'])
        connected, mode = body['connected'], body.get('mode', 'voice')
        if not isinstance(connected, bool) or mode not in ('voice', 'manual'):
            raise ValueError('invalid heartbeat')
        with self.lock:
            if self.stopping:
                raise RuntimeError('server is shutting down')
            self.check_watchdog()
            self.flight.drone.check()
            if mode == 'manual':
                if owner != self.manual_session:
                    raise RuntimeError('manual control belongs to another page or has not been acquired')
                if not connected:
                    self._halt('manual page disconnected; restart only after landing')
                else:
                    self.manual_seen = self.clock()
            elif not connected:
                if owner == self.voice_session:
                    self.voice_session = None
                    if not self.manual_session and self.voice_watchdog:
                        self._halt('voice disconnected; restart only after landing')
            else:
                if self.voice_session not in (None, owner):
                    raise RuntimeError('voice control belongs to another session')
                self.voice_session, self.voice_seen = owner, self.clock()
            return {'ok': True, 'state': self.state()}

    def control(self, body):
        fields(body, ('mode', 'session', 'confirm_grounded'), ('mode', 'session'))
        owner = session_id(body['session'])
        with self.lock:
            if self.stopping:
                raise RuntimeError('server is shutting down')
            self.check_watchdog()
            self.flight.drone.check()
            if body['mode'] == 'manual':
                if self.manual_session not in (None, owner):
                    raise RuntimeError('manual control belongs to another page')
                if self.flight.busy in ('takeoff', 'land'):
                    raise RuntimeError('wait for takeoff or landing to finish')
                if self.flight.busy:
                    self.flight.request('hover')
                self.manual_session, self.manual_seen = owner, self.clock()
            elif body['mode'] == 'voice':
                if owner != self.manual_session:
                    raise RuntimeError('only the current manual page may release control')
                if body.get('confirm_grounded') is not True or self.flight.flying or self.flight.busy:
                    raise RuntimeError('land, wait for motion to finish and confirm grounded before release')
                self.manual_session = self.voice_session = None
                self.flight.drone.neutral()
            else:
                raise ValueError('mode must be manual or voice')
            self.event('control', mode=body['mode'])
            return {'ok': True, 'state': self.state()}

    def _guard(self, name, owner, manual=False):
        if self.stopping:
            raise RuntimeError('server is shutting down')
        self.check_watchdog()
        if name in ('none', 'estop', 'land'):
            return
        if manual:
            if not owner or owner != self.manual_session:
                raise RuntimeError('acquire manual control in this page first')
        elif self.manual_session:
            raise RuntimeError('manual page owns movement; voice landing and stop remain available')
        elif self.voice_watchdog and (not owner or owner != self.voice_session or
                                     self.clock() - self.voice_seen >= self.HEARTBEAT_TIMEOUT):
            raise RuntimeError('voice link is not ready; wait for a fresh heartbeat')

    def action(self, body, owner=None, manual=False):
        fields(body, ('name', 'emotion', 'evidence'), ('name',))
        name, emotion, evidence = body['name'], body.get('emotion', 'unknown'), body.get('evidence', '')
        if not isinstance(name, str) or name not in FlightCheck.NAMES | {'none'}:
            raise ValueError('unknown or disabled action')
        if not isinstance(emotion, str) or emotion not in EMOTIONS:
            raise ValueError('invalid emotion')
        if not isinstance(evidence, str) or len(evidence) > 200:
            raise ValueError('evidence must be text of at most 200 characters')
        with self.lock:
            self._guard(name, owner, manual)
            if name != 'none':
                self.flight.request(name)
                self.event('action', name=name, source='manual' if manual else 'voice', status='accepted_not_verified_complete')
            self.last_observation = {'emotion': emotion, 'evidence': evidence, 'received_at': time.time()}
            return {'ok': True, 'name': name,
                    'status': 'observed' if name == 'none' else 'accepted_not_verified_complete',
                    'state': self.state()}

    def save_skill(self, body):
        fields(body, ('name', 'steps', 'overwrite'), ('name', 'steps'))
        with self.lock:
            if self.stopping:
                raise RuntimeError('server is shutting down')
            skill = self.skills.save(body['name'], body['steps'], body.get('overwrite', False))
            self.event('skill_saved', name=skill['name'])
            return {'ok': True, 'status': 'saved_not_executed', 'skill': skill}

    def run_skill(self, body, owner=None):
        fields(body, ('name', 'manual'), ('name',))
        manual = body.get('manual', False)
        if not isinstance(manual, bool):
            raise ValueError('manual must be boolean')
        with self.lock:
            self._guard('skill', owner, manual)
            steps = self.skills.get(body['name'])
            self.flight.request_sequence(body['name'], steps)
            self.event('skill', name=body['name'], source='manual' if manual else 'voice', status='accepted_not_verified_complete')
            return {'ok': True, 'status': 'accepted_not_verified_complete', 'state': self.state()}

    def interaction(self, body):
        fields(body, ('phase', 'heard', 'reply'), ('phase',))
        if body['phase'] not in ('ready', 'listening', 'replying'):
            raise ValueError('invalid interaction phase')
        if any(not isinstance(body.get(key, ''), str) or len(body.get(key, '')) > limit
               for key, limit in (('heard', 160), ('reply', 1000))):
            raise ValueError('invalid interaction text')
        with self.lock:
            self.last_interaction = dict(body)
            return {'ok': True}

    def close(self):
        with self.lock:
            if self._stop.is_set():
                return
            self.stopping = True
            self._stop.set()
        self._watchdog.join(timeout=1)
        if self.flight:
            self.flight.close()


def make_server(address, service):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def send(self, status, data, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def reply(self, status, body):
            self.send(status, json.dumps(body, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

        def authorized(self):
            supplied = self.headers.get('Authorization', '')
            if not hmac.compare_digest(supplied.encode(), ('Bearer ' + service.token).encode()):
                self.reply(401, {'ok': False, 'error': 'unauthorized'})
                return False
            return True

        def do_GET(self):
            assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                      '/app.js': ('app.js', 'application/javascript; charset=utf-8'),
                      '/style.css': ('style.css', 'text/css; charset=utf-8')}
            if self.path in assets:
                name, mime = assets[self.path]
                try:
                    self.send(200, (STATIC / name).read_bytes(), mime)
                except OSError:
                    self.reply(404, {'ok': False, 'error': 'dashboard asset missing'})
                return
            if not self.authorized():
                return
            if self.path == '/state':
                self.reply(200, service.state())
            elif self.path == '/skills':
                self.reply(200, {'ok': True, 'skills': service.skills.list()})
            elif self.path == '/events':
                with service.lock:
                    events = list(service.events)
                self.reply(200, {'ok': True, 'events': events})
            else:
                self.reply(404, {'ok': False, 'error': 'not found'})

        def do_POST(self):
            if not self.authorized():
                return
            paths = ('/action', '/manual-action', '/state', '/heartbeat', '/control', '/interaction', '/skills', '/skills/run')
            if self.path not in paths:
                self.reply(404, {'ok': False, 'error': 'not found'})
                return
            try:
                if self.headers.get('Transfer-Encoding'):
                    raise ValueError('chunked requests are unsupported')
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4096:
                    raise ValueError('JSON body must be 1..4096 bytes')
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError('incomplete body')
                body = json.loads(raw)
                owner = self.headers.get('X-Pet-Session')
                if self.path == '/state':
                    if body != {}:
                        raise ValueError('state takes an empty JSON object')
                    result = service.state()
                elif self.path in ('/action', '/manual-action'):
                    result = service.action(body, owner, manual=self.path == '/manual-action')
                elif self.path == '/heartbeat':
                    result = service.heartbeat(body)
                elif self.path == '/control':
                    result = service.control(body)
                elif self.path == '/interaction':
                    result = service.interaction(body)
                elif self.path == '/skills':
                    result = service.save_skill(body)
                else:
                    result = service.run_skill(body, owner)
                self.reply(200, result)
            except (ValueError, UnicodeError) as exc:
                self.reply(400, {'ok': False, 'error': str(exc)})
            except RuntimeError as exc:
                service.event('rejected', path=self.path, reason=str(exc)[:200])
                self.reply(409, {'ok': False, 'error': str(exc), 'state': service.state()})
            except (OSError, TimeoutError):
                self.reply(500, {'ok': False, 'error': 'local storage or connection unavailable; no automatic retry'})

        def log_message(self, fmt, *args):
            pass  # Never log tokens, raw bodies or media.

    server = ThreadingHTTPServer(address, Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--http-port', default=8765, type=int)
    parser.add_argument('--port', help='bridge serial port')
    parser.add_argument('--mac')
    parser.add_argument('--token-file', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--gentle', action='store_true')
    parser.add_argument('--reverse-roll', action='store_true')
    parser.add_argument('--confirm-grounded', action='store_true')
    parser.add_argument('--voice-watchdog', action='store_true')
    parser.add_argument('--skills-file', type=Path, default=Path('.local/skills.json'))
    args = parser.parse_args()
    token = args.token_file.read_text().strip() if args.token_file else os.environ.get('PET_TOKEN', '')
    if not token or any(c.isspace() for c in token) or not token.isascii():
        parser.error('provide an ASCII token via --token-file or PET_TOKEN')
    if not args.dry_run and not args.confirm_grounded:
        parser.error('real hardware requires --confirm-grounded after fresh aircraft power-on')
    config = Config(roll_sign=-1 if args.reverse_roll else 1)
    if args.gentle:
        config = replace(config, **GENTLE_MOTIONS)
    skills = SkillStore(args.skills_file)
    service = Service(None, token, voice_watchdog=args.voice_watchdog, skills=skills)
    server = None
    try:
        server = make_server((args.host, args.http_port), service)
        service.flight = FlightCheck(Drone(args.port, dry_run=args.dry_run, mac=args.mac, config=config))
        def stop(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        print(f"{'DRY RUN' if args.dry_run else 'REAL HARDWARE'} HTTP {args.host}:{args.http_port}; no action on startup", flush=True)
        server.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.server_close()
        service.close()


if __name__ == '__main__':
    main()
