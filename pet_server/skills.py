"""Bounded, persistent named motion sequences. Saving never starts a flight."""
import json
import os
import re
import tempfile
import threading
from pathlib import Path

MOTIONS = frozenset({'spin', 'nod', 'left', 'right', 'hover'})
NAME = re.compile(r'[\w\u4e00-\u9fff-]{1,24}\Z', re.UNICODE)
MAX_STEPS = 8
MAX_SKILLS = 50


def validate_skill(name, steps):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError('skill name must be 1..24 letters, digits, Chinese characters, _ or -')
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError('a skill requires 1..8 motion steps')
    if any(not isinstance(step, str) or step not in MOTIONS for step in steps):
        raise ValueError('skills allow spin, nod, left, right and hover only; no takeoff or landing')
    return list(steps)


class SkillStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        self.lock = threading.RLock()
        self.items = {}
        if self.path and self.path.exists():
            if self.path.stat().st_size > 65536:
                raise ValueError('skill file exceeds 64 KiB')
            payload = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(payload, dict) or payload.get('version') != 1 or not isinstance(payload.get('skills'), dict):
                raise ValueError('invalid skill file format')
            if len(payload['skills']) > MAX_SKILLS:
                raise ValueError('too many skills')
            self.items = {name: validate_skill(name, steps) for name, steps in payload['skills'].items()}

    def list(self):
        with self.lock:
            return [{'name': name, 'steps': list(steps)} for name, steps in sorted(self.items.items())]

    def get(self, name):
        with self.lock:
            if not isinstance(name, str) or name not in self.items:
                raise ValueError('unknown skill')
            return list(self.items[name])

    def save(self, name, steps, overwrite=False):
        steps = validate_skill(name, steps)
        if not isinstance(overwrite, bool):
            raise ValueError('overwrite must be boolean')
        with self.lock:
            if name in self.items and not overwrite:
                raise ValueError('skill exists; explicit overwrite is required')
            if name not in self.items and len(self.items) >= MAX_SKILLS:
                raise ValueError('at most 50 skills are allowed')
            updated = dict(self.items)
            updated[name] = steps
            self._persist(updated)
            self.items = updated
        return {'name': name, 'steps': list(steps)}

    def _persist(self, items):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.skills-', dir=str(self.path.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump({'version': 1, 'skills': items}, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
