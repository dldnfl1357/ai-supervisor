"""Persistent per-project session state.

Replaces the in-memory ApprovalStore so that thread/turn mappings survive
supervisor restarts. One active Slack thread per tmux session — every turn
appends to that thread instead of creating a new one.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Lock


@dataclass
class SessionState:
    name: str
    tmux_session: str
    thread_ts: str | None = None
    turn_count: int = 0
    last_notify_at: str | None = None
    last_reported_turn_count: int = 0
    last_message: str | None = None


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()
        self._sessions: dict[str, SessionState] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text())
            for name, d in data.get("sessions", {}).items():
                self._sessions[name] = SessionState(**d)
        except Exception:
            # Corrupt file — start fresh; caller should notice via empty store.
            self._sessions = {}

    def _save_locked(self) -> None:
        payload = {"sessions": {n: asdict(s) for n, s in self._sessions.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        tmp.replace(self.path)

    def get(self, name: str) -> SessionState | None:
        with self._lock:
            return self._sessions.get(name)

    def ensure(self, name: str, tmux_session: str) -> SessionState:
        with self._lock:
            s = self._sessions.get(name)
            if s is None:
                s = SessionState(name=name, tmux_session=tmux_session)
                self._sessions[name] = s
                self._save_locked()
            elif s.tmux_session != tmux_session:
                s.tmux_session = tmux_session
                self._save_locked()
            return s

    def set_thread(self, name: str, thread_ts: str) -> None:
        with self._lock:
            s = self._sessions.get(name)
            if s is not None:
                s.thread_ts = thread_ts
                self._save_locked()

    def clear_thread(self, name: str) -> None:
        with self._lock:
            s = self._sessions.get(name)
            if s is not None:
                s.thread_ts = None
                self._save_locked()

    def record_turn(self, name: str, message: str) -> None:
        with self._lock:
            s = self._sessions.get(name)
            if s is not None:
                s.turn_count += 1
                s.last_notify_at = datetime.now().isoformat(timespec="seconds")
                s.last_message = message or None
                self._save_locked()

    def find_by_thread(self, thread_ts: str) -> SessionState | None:
        with self._lock:
            for s in self._sessions.values():
                if s.thread_ts == thread_ts:
                    return s
            return None

    def all(self) -> list[SessionState]:
        with self._lock:
            return list(self._sessions.values())

    def mark_reported(self, name: str) -> None:
        with self._lock:
            s = self._sessions.get(name)
            if s is not None:
                s.last_reported_turn_count = s.turn_count
                self._save_locked()
