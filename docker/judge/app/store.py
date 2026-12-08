"""Persistent state of the judge (SQLite) and change notification."""
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from contest import Contest

# Verdicts that incur the 20 minute penalty when the problem is eventually solved.
PENALTY_VERDICTS = {'TIMELIMIT', 'RUN-ERROR', 'WRONG-ANSWER', 'OUTPUT-LIMIT', 'NO-OUTPUT'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS submissions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    submit_time    REAL NOT NULL,
    problem        TEXT NOT NULL,
    language       TEXT NOT NULL,
    entry_point    TEXT,
    late           INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'queued',   -- queued | judging | done
    verdict        TEXT,
    max_runtime    REAL,
    compile_output TEXT,
    judge_log      TEXT,
    judged_at      REAL
);
CREATE TABLE IF NOT EXISTS submission_files (
    submission_id INTEGER NOT NULL,
    rank          INTEGER NOT NULL,
    filename      TEXT NOT NULL,
    content       BLOB NOT NULL,
    PRIMARY KEY (submission_id, rank)
);
CREATE TABLE IF NOT EXISTS testcase_results (
    submission_id INTEGER NOT NULL,
    rank          INTEGER NOT NULL,
    testcase      TEXT NOT NULL,
    verdict       TEXT NOT NULL,
    runtime       REAL,
    message       TEXT,
    PRIMARY KEY (submission_id, rank)
);
CREATE TABLE IF NOT EXISTS printouts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    print_time REAL NOT NULL,
    filename   TEXT NOT NULL,
    language   TEXT,
    content    BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS keyboard_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    event_time REAL NOT NULL,
    event      TEXT NOT NULL,
    actor      TEXT,
    target     TEXT,
    holder     TEXT
);
"""


class Notifier:
    """A version counter that long-polling requests can wait on."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        # Start from the wall clock so that versions keep increasing across restarts.
        self.version = int(time.time() * 1000)

    def bump(self, update=None) -> int:
        """Increment the version and wake up all waiters.  `update(version)`
        runs under the lock, so waiters never see a half-updated state."""
        with self._cond:
            self.version += 1
            if update is not None:
                update(self.version)
            self._cond.notify_all()
            return self.version

    def wait_for(self, predicate, timeout: float) -> None:
        with self._cond:
            self._cond.wait_for(predicate, timeout)


class Store:
    def __init__(self, path: str, contest: Contest, notifier: Notifier) -> None:
        self.contest = contest
        self.notifier = notifier
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute('PRAGMA journal_mode=WAL')
        self._db.executescript(SCHEMA)

    # ------------------------------------------------------------------ utils
    def _q(self, sql: str, args: tuple = ()) -> List[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            cur = self._db.execute(sql, args)
            return cur.lastrowid

    # ------------------------------------------------------------------- meta
    def get_meta(self, key: str) -> Optional[str]:
        rows = self._q('SELECT value FROM meta WHERE key = ?', (key,))
        return rows[0]['value'] if rows else None

    def set_meta(self, key: str, value: Optional[str]) -> None:
        if value is None:
            self._x('DELETE FROM meta WHERE key = ?', (key,))
        else:
            self._x('INSERT INTO meta (key, value) VALUES (?, ?) '
                    'ON CONFLICT(key) DO UPDATE SET value = excluded.value', (key, value))

    # ---------------------------------------------------------- contest time
    def contest_times(self) -> Tuple[Optional[float], Optional[float]]:
        start = self.get_meta('start_time')
        if start is None:
            return None, None
        end = self.get_meta('end_time')
        start_f = float(start)
        return start_f, (float(end) if end is not None else start_f + self.contest.duration)

    def contest_state(self, now: Optional[float] = None) -> str:
        """not_scheduled | scheduled | running | ended"""
        now = time.time() if now is None else now
        start, end = self.contest_times()
        if start is None:
            return 'not_scheduled'
        if now < start:
            return 'scheduled'
        if now < end:
            return 'running'
        return 'ended'

    def started(self, now: Optional[float] = None) -> bool:
        return self.contest_state(now) in ('running', 'ended')

    def schedule_start(self, at: float, duration: Optional[int] = None) -> None:
        with self._lock:
            self.set_meta('start_time', repr(float(at)))
            if duration is None:
                self.set_meta('end_time', None)
            else:
                self.set_meta('end_time', repr(float(at) + duration))
        self.notifier.bump()

    def end_now(self) -> None:
        self.set_meta('end_time', repr(time.time()))
        self.notifier.bump()

    def reset(self) -> None:
        with self._lock:
            for table in ('submissions', 'submission_files', 'testcase_results',
                          'printouts', 'keyboard_log', 'meta'):
                self._db.execute(f'DELETE FROM {table}')
            self._db.execute("DELETE FROM sqlite_sequence")
        self.notifier.bump()

    # ------------------------------------------------------------ submissions
    def add_submission(self, problem: str, language: str, entry_point: Optional[str],
                       files: List[Tuple[str, bytes]], submit_time: float, late: bool,
                       status: str = 'queued', verdict: Optional[str] = None) -> int:
        with self._lock:
            self._db.execute('BEGIN')
            try:
                sid = self._db.execute(
                    'INSERT INTO submissions (submit_time, problem, language, entry_point, late, status, verdict) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (submit_time, problem, language, entry_point, int(late), status, verdict)).lastrowid
                for rank, (name, content) in enumerate(files):
                    self._db.execute('INSERT INTO submission_files (submission_id, rank, filename, content) '
                                     'VALUES (?, ?, ?, ?)', (sid, rank, name, content))
                self._db.execute('COMMIT')
            except Exception:
                self._db.execute('ROLLBACK')
                raise
        self.notifier.bump()
        return sid

    def next_queued(self) -> Optional[sqlite3.Row]:
        rows = self._q("SELECT * FROM submissions WHERE status = 'queued' ORDER BY id LIMIT 1")
        return rows[0] if rows else None

    def requeue_unfinished(self) -> None:
        self._x("UPDATE submissions SET status = 'queued' WHERE status = 'judging'")

    def mark_judging(self, sid: int) -> None:
        with self._lock:
            self._db.execute("UPDATE submissions SET status = 'judging', verdict = NULL, max_runtime = NULL, "
                             "compile_output = NULL, judge_log = NULL, judged_at = NULL WHERE id = ?", (sid,))
            self._db.execute('DELETE FROM testcase_results WHERE submission_id = ?', (sid,))
        self.notifier.bump()

    def add_testcase_result(self, sid: int, rank: int, testcase: str, verdict: str,
                            runtime: Optional[float], message: str) -> None:
        self._x('INSERT OR REPLACE INTO testcase_results (submission_id, rank, testcase, verdict, runtime, message) '
                'VALUES (?, ?, ?, ?, ?, ?)', (sid, rank, testcase, verdict, runtime, message))

    def finish(self, sid: int, verdict: str, max_runtime: Optional[float],
               compile_output: Optional[str], judge_log: Optional[str]) -> None:
        self._x("UPDATE submissions SET status = 'done', verdict = ?, max_runtime = ?, compile_output = ?, "
                "judge_log = ?, judged_at = ? WHERE id = ?",
                (verdict, max_runtime, compile_output, judge_log, time.time(), sid))
        self.notifier.bump()

    def rejudge(self, sid: int) -> bool:
        with self._lock:
            row = self._q('SELECT status FROM submissions WHERE id = ?', (sid,))
            if not row:
                return False
            self._db.execute("UPDATE submissions SET status = 'queued', verdict = NULL WHERE id = ?", (sid,))
        self.notifier.bump()
        return True

    def submissions(self) -> List[sqlite3.Row]:
        return self._q('SELECT * FROM submissions ORDER BY id')

    def submission(self, sid: int) -> Optional[sqlite3.Row]:
        rows = self._q('SELECT * FROM submissions WHERE id = ?', (sid,))
        return rows[0] if rows else None

    def submission_files(self, sid: int) -> List[sqlite3.Row]:
        return self._q('SELECT * FROM submission_files WHERE submission_id = ? ORDER BY rank', (sid,))

    def testcase_results(self, sid: int) -> List[sqlite3.Row]:
        return self._q('SELECT * FROM testcase_results WHERE submission_id = ? ORDER BY rank', (sid,))

    # --------------------------------------------------------------- printing
    def add_printout(self, filename: str, language: Optional[str], content: bytes) -> int:
        pid = self._x('INSERT INTO printouts (print_time, filename, language, content) VALUES (?, ?, ?, ?)',
                      (time.time(), filename, language, content))
        self.notifier.bump()
        return pid

    def printouts(self) -> List[sqlite3.Row]:
        return self._q('SELECT id, print_time, filename, language, length(content) AS size '
                       'FROM printouts ORDER BY id DESC')

    def printout(self, pid: int) -> Optional[sqlite3.Row]:
        rows = self._q('SELECT * FROM printouts WHERE id = ?', (pid,))
        return rows[0] if rows else None

    # --------------------------------------------------------------- keyboard
    def log_keyboard(self, event: str, actor: Optional[str], target: Optional[str], holder: Optional[str]) -> None:
        self._x('INSERT INTO keyboard_log (event_time, event, actor, target, holder) VALUES (?, ?, ?, ?, ?)',
                (time.time(), event, actor, target, holder))

    def keyboard_log(self, limit: int = 200) -> List[sqlite3.Row]:
        return self._q('SELECT * FROM keyboard_log ORDER BY id DESC LIMIT ?', (limit,))

    def keyboard_usage(self, now: float) -> Dict[str, float]:
        """Seconds each member held the keyboard during the contest."""
        start, end = self.contest_times()
        if start is None:
            return {}
        rows = self._q('SELECT event_time, holder FROM keyboard_log ORDER BY id')
        usage: Dict[str, float] = {}
        cur_holder, cur_since = None, start
        lo, hi = start, min(now, end)
        for r in rows:
            t = r['event_time']
            if cur_holder:
                a, b = max(cur_since, lo), min(t, hi)
                if b > a:
                    usage[cur_holder] = usage.get(cur_holder, 0.0) + (b - a)
            cur_holder, cur_since = r['holder'], t
        if cur_holder:
            a, b = max(cur_since, lo), hi
            if b > a:
                usage[cur_holder] = usage.get(cur_holder, 0.0) + (b - a)
        return usage

    # ---------------------------------------------------------------- scoring
    def score(self) -> Dict[str, Any]:
        """The team's scoreboard row (DOMjudge rules: penalty for rejected
        runs before the first correct one, compile errors are free)."""
        start, _ = self.contest_times()
        subs = [s for s in self.submissions() if not s['late']]
        cells = []
        solved = 0
        total_time = 0
        for prob in self.contest.problems:
            tries = pending = penalties = 0
            solved_minute = None
            for s in subs:
                if s['problem'] != prob.label:
                    continue
                if s['status'] != 'done':
                    tries += 1
                    pending += 1
                    continue
                verdict = s['verdict']
                if verdict == 'CORRECT':
                    tries += 1
                    solved_minute = int((s['submit_time'] - start) // 60) if start is not None else 0
                    break
                if verdict in PENALTY_VERDICTS:
                    tries += 1
                    penalties += 1
            if solved_minute is not None:
                state = 'solved'
                solved += 1
                total_time += solved_minute + self.contest.penalty_minutes * penalties
            elif pending:
                state = 'pending'
            elif tries:
                state = 'failed'
            else:
                state = 'untried'
            cells.append({'label': prob.label, 'color': prob.color, 'state': state, 'tries': tries,
                          'pending': pending, 'minute': solved_minute})
        return {'solved': solved, 'time': total_time, 'cells': cells}
