"""The single "keyboard" of the team PC.

Only the holder may type.  Members take / release / request / give it via
the VSCode extension or the web page.  This module only keeps the state;
enforcement (read-only editors) is done by the VSCode extension.
"""
import threading
import time
from typing import Any, Dict, List, Optional

from store import Notifier, Store

MAX_NAME = 32


class KeyboardError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def clean_name(name: Any) -> str:
    if not isinstance(name, str):
        raise KeyboardError('name is required', 400)
    name = ' '.join(name.split())
    if not name:
        raise KeyboardError('name is required', 400)
    if len(name) > MAX_NAME:
        raise KeyboardError(f'name must be at most {MAX_NAME} characters', 400)
    return name


class Keyboard:
    def __init__(self, store: Store, notifier: Notifier) -> None:
        self.store = store
        self.notifier = notifier
        self._lock = threading.Lock()
        self.holder: Optional[str] = store.get_meta('kb_holder')
        since = store.get_meta('kb_since')
        self.since: Optional[float] = float(since) if since else None
        self.requests: List[Dict[str, Any]] = []
        self.event: Optional[Dict[str, Any]] = None
        self.event_seq = 0
        self.version = notifier.version

    # ----------------------------------------------------------------- state
    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return self._snapshot_locked()

    def wait(self, since_version: Optional[int], timeout: float) -> Dict[str, Any]:
        if since_version is not None:
            self.notifier.wait_for(lambda: self.version != since_version, timeout)
        return self.snapshot()

    def _changed(self, event: str, actor: Optional[str], target: Optional[str] = None) -> None:
        # caller holds self._lock
        self.event_seq += 1
        self.event = {'seq': self.event_seq, 'type': event, 'actor': actor, 'target': target,
                      'holder': self.holder, 'time': time.time()}
        self.store.set_meta('kb_holder', self.holder)
        self.store.set_meta('kb_since', repr(self.since) if self.since else None)
        self.store.log_keyboard(event, actor, target, self.holder)
        self.notifier.bump(self._set_version)

    def _set_version(self, version: int) -> None:
        self.version = version

    def _set_holder(self, name: Optional[str]) -> None:
        self.holder = name
        self.since = time.time() if name else None
        if name:
            self.requests = [r for r in self.requests if r['name'] != name]

    # --------------------------------------------------------------- actions
    def take(self, name: Any, force: bool = False) -> Dict[str, Any]:
        name = clean_name(name)
        with self._lock:
            if self.holder == name:
                return self._snapshot_locked()
            if self.holder and not force:
                raise KeyboardError(f'{self.holder} がキーボードを使用中です')
            previous = self.holder
            self._set_holder(name)
            self._changed('force-take' if previous else 'take', name, previous)
            return self._snapshot_locked()

    def release(self, name: Any) -> Dict[str, Any]:
        """Release the keyboard; it goes to the first member waiting for it."""
        name = clean_name(name)
        with self._lock:
            if self.holder != name:
                raise KeyboardError('キーボードを持っていません')
            if self.requests:
                successor = self.requests[0]['name']
                self._set_holder(successor)
                self._changed('give', name, successor)
            else:
                self._set_holder(None)
                self._changed('release', name)
            return self._snapshot_locked()

    def request(self, name: Any) -> Dict[str, Any]:
        name = clean_name(name)
        with self._lock:
            if self.holder is None:
                self._set_holder(name)
                self._changed('take', name)
                return self._snapshot_locked()
            if self.holder == name:
                return self._snapshot_locked()
            if not any(r['name'] == name for r in self.requests):
                self.requests.append({'name': name, 'time': time.time()})
            self._changed('request', name, self.holder)
            return self._snapshot_locked()

    def cancel(self, name: Any) -> Dict[str, Any]:
        name = clean_name(name)
        with self._lock:
            before = len(self.requests)
            self.requests = [r for r in self.requests if r['name'] != name]
            if len(self.requests) != before:
                self._changed('cancel', name)
            return self._snapshot_locked()

    def give(self, name: Any, to: Any) -> Dict[str, Any]:
        name = clean_name(name)
        to = clean_name(to)
        with self._lock:
            if self.holder != name:
                raise KeyboardError('キーボードを持っていません')
            if to == name:
                return self._snapshot_locked()
            self._set_holder(to)
            self._changed('give', name, to)
            return self._snapshot_locked()

    def reset(self) -> None:
        with self._lock:
            self.holder = None
            self.since = None
            self.requests = []
            self.event = None
            self.notifier.bump(self._set_version)

    def _snapshot_locked(self) -> Dict[str, Any]:
        return {
            'version': self.version,
            'holder': self.holder,
            'since': self.since,
            'requests': list(self.requests),
            'event': dict(self.event) if self.event else None,
            'now': time.time(),
        }
