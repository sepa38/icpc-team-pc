"""Compile and run submissions against the judge data (DOMjudge-like).

Each submission is compiled and run as the unprivileged user `judgerun`
with resource limits mirroring the contest's Judging Notes:
  * CPU time limit per problem (verdict uses CPU time; the process is killed
    at limit + max(1s, 10%), like DOMjudge's default overshoot),
  * 2 GB memory, 8 MB output, 64 processes,
  * unlimited stack (bounded by the memory limit),
  * compilation: 30 s, 2 GB.
DOMjudge limits memory with cgroups, i.e. it counts memory actually used
(resident set), not reserved address space.  Unprivileged containers cannot
create cgroups, so the resident set size is watched instead (and the peak
reported by wait4 is checked afterwards); the address space limit is only a
safety net at twice the memory limit.  (PyPy, for instance, reserves about
twice the memory it uses during deep recursion.)
Test cases are run in order and judging stops at the first failure.
"""
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from contest import Contest, Language, Problem
from store import Store

log = logging.getLogger('judge')

RUN_USER = 'judgerun'
WORK_ROOT = os.environ.get('JUDGE_WORK_DIR', '/var/lib/judge-work')
PYPY = '/usr/local/bin/pypy3'

BASE_ENV = {
    'PATH': '/usr/local/bin:/usr/bin:/bin',
    'LANG': 'C.UTF-8',
    'LC_ALL': 'C.UTF-8',
    'HOME': '/nonexistent',
    'TMPDIR': '/tmp',
    'TZ': os.environ.get('TZ', 'Asia/Tokyo'),
}
COMPILE_OUTPUT_LIMIT = 64 * 1024
CHECKER_TIMEOUT = 60
EXITCODE_AC = 42
EXITCODE_WA = 43
ADDRESS_SPACE_FACTOR = 2        # address-space safety net = factor * memory limit
RSS_POLL_INTERVAL = 0.02        # seconds

FLOAT_RE = re.compile(rb'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$')


class JudgeError(Exception):
    pass


@dataclass
class ProcResult:
    exitcode: Optional[int]     # None when killed by a signal
    signal: Optional[int]
    cpu: float                  # user + sys seconds
    wall: float
    wall_killed: bool
    finished_at: float          # time.monotonic() when it exited
    maxrss: int = 0             # peak resident set size in bytes
    mem_killed: bool = False    # killed for exceeding the memory limit

    @property
    def ok(self) -> bool:
        return self.signal is None and self.exitcode == 0


# --------------------------------------------------------------------------
# process helpers
# --------------------------------------------------------------------------
def limited(cmd: Sequence[str], *, cpu: int, mem: int, nproc: int, fsize: int,
            unlimited_stack: bool = True) -> List[str]:
    """Wrap `cmd` so that it runs as RUN_USER under resource limits."""
    args = ['prlimit', f'--cpu={cpu}', f'--as={mem}', f'--nproc={nproc}', f'--fsize={fsize}', '--core=0']
    if unlimited_stack:
        args.append('--stack=unlimited')
    args += ['--', 'setpriv', f'--reuid={RUN_USER}', f'--regid={RUN_USER}', '--clear-groups',
             '--no-new-privs', '--', *cmd]
    return args


def read_rss(pid: int) -> int:
    """Current resident set size of a process in bytes (0 if unknown)."""
    try:
        with open(f'/proc/{pid}/status', 'rb') as f:
            for line in f:
                if line.startswith(b'VmRSS:'):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def wait_procs(procs: Sequence[subprocess.Popen], wall_limit: float,
               watch: Sequence[subprocess.Popen] = (), rss_limit: Optional[int] = None) -> Dict[int, ProcResult]:
    """Wait for all processes; kill every one still alive after `wall_limit`
    seconds, and kill a process in `watch` as soon as its resident set
    exceeds `rss_limit` bytes.  Uses wait4() for CPU time and peak memory."""
    results: Dict[int, ProcResult] = {}
    lock = threading.Lock()
    start = time.monotonic()
    killed_by_wall, killed_by_mem = set(), set()

    def waiter(p: subprocess.Popen) -> None:
        _, status, ru = os.wait4(p.pid, 0)
        now = time.monotonic()
        p.returncode = os.waitstatus_to_exitcode(status)
        with lock:
            results[p.pid] = ProcResult(
                exitcode=os.WEXITSTATUS(status) if os.WIFEXITED(status) else None,
                signal=os.WTERMSIG(status) if os.WIFSIGNALED(status) else None,
                cpu=ru.ru_utime + ru.ru_stime,
                wall=now - start,
                wall_killed=False,
                finished_at=now,
                maxrss=ru.ru_maxrss * 1024,
            )

    def kill(p: subprocess.Popen) -> None:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    threads = [threading.Thread(target=waiter, args=(p,), daemon=True) for p in procs]
    for t in threads:
        t.start()
    deadline = start + wall_limit
    while True:
        alive = [t for t in threads if t.is_alive()]
        if not alive:
            break
        now = time.monotonic()
        if now >= deadline:
            for p in procs:
                with lock:
                    done = p.pid in results
                if not done:
                    killed_by_wall.add(p.pid)
                    kill(p)
            break
        if rss_limit is not None:
            for p in watch:
                with lock:
                    done = p.pid in results
                if not done and p.pid not in killed_by_mem and read_rss(p.pid) > rss_limit:
                    killed_by_mem.add(p.pid)
                    kill(p)
        alive[0].join(min(RSS_POLL_INTERVAL, max(0.0, deadline - now)))
    for t in threads:
        t.join()
    for pid in killed_by_wall:
        results[pid].wall_killed = True
    for pid in killed_by_mem:
        results[pid].mem_killed = True
    return results


def kill_leftovers() -> None:
    """Kill every process of the run user (e.g. forked children)."""
    subprocess.run(['pkill', '-KILL', '-u', RUN_USER], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------------------------------
# output validation
# --------------------------------------------------------------------------
def _parse_float(tok: bytes) -> Optional[float]:
    if not FLOAT_RE.match(tok):
        return None
    try:
        return float(tok)
    except ValueError:
        return None


def compare_tokens(ans: bytes, out: bytes, float_tolerance: Optional[float] = None) -> Tuple[bool, str]:
    """DOMjudge/Kattis default validator: whitespace-insensitive and
    case-insensitive token comparison, optional float tolerance
    (absolute or relative)."""
    a, o = ans.split(), out.split()
    for i, (x, y) in enumerate(zip(a, o), 1):
        if x == y:
            continue
        if float_tolerance is not None:
            fx = _parse_float(x)
            if fx is not None:
                fy = _parse_float(y)
                if fy is None:
                    return False, f'token {i}: expected a number {x.decode(errors="replace")!r}, got {y[:50].decode(errors="replace")!r}'
                diff = abs(fx - fy)
                if diff <= float_tolerance or diff <= float_tolerance * abs(fx):
                    continue
                return False, f'token {i}: expected {fx!r}, got {fy!r} (diff {diff:.3g})'
        if x.lower() == y.lower():
            continue
        return False, f'token {i}: expected {x[:50].decode(errors="replace")!r}, got {y[:50].decode(errors="replace")!r}'
    if len(a) != len(o):
        return False, f'expected {len(a)} tokens, got {len(o)}'
    return True, 'OK'


def testcase_files(prob: Problem) -> List[Tuple[str, str, str]]:
    """[(name, input path, answer path)] sorted by name."""
    d = prob.data_dir
    names = sorted(f[:-3] for f in os.listdir(d) if f.endswith('.in'))
    return [(n, os.path.join(d, n + '.in'), os.path.join(d, n + '.ans')) for n in names]


# --------------------------------------------------------------------------
# the judge
# --------------------------------------------------------------------------
class Judger(threading.Thread):
    def __init__(self, store: Store, contest: Contest) -> None:
        super().__init__(name='judger', daemon=True)
        self.store = store
        self.contest = contest
        self._wakeup = threading.Event()

    def notify(self) -> None:
        self._wakeup.set()

    def run(self) -> None:
        os.makedirs(WORK_ROOT, mode=0o755, exist_ok=True)
        self.store.requeue_unfinished()
        while True:
            sub = self.store.next_queued()
            if sub is None:
                self._wakeup.wait(5)
                self._wakeup.clear()
                continue
            try:
                self.judge(sub)
            except Exception as e:  # never let the judge thread die
                log.exception('judging s%s failed', sub['id'])
                self.store.finish(sub['id'], 'JUDGE-ERROR', None, None, f'internal error: {e!r}')

    # ------------------------------------------------------------- judging
    def judge(self, sub) -> None:
        sid = sub['id']
        prob = self.contest.problem(sub['problem'])
        lang = self.contest.language(sub['language'])
        if prob is None or lang is None:
            raise JudgeError(f'unknown problem/language {sub["problem"]}/{sub["language"]}')
        log.info('judging s%d (%s, %s)', sid, prob.label, lang.id)
        self.store.mark_judging(sid)

        workdir = os.path.join(WORK_ROOT, str(sid))
        shutil.rmtree(workdir, ignore_errors=True)
        os.makedirs(workdir, mode=0o755)
        builddir = os.path.join(workdir, 'build')
        outdir = os.path.join(workdir, 'out')
        os.mkdir(builddir, 0o755)
        os.mkdir(outdir, 0o700)
        try:
            names = []
            for f in self.store.submission_files(sid):
                path = os.path.join(builddir, f['filename'])
                with open(path, 'wb') as fp:
                    fp.write(f['content'])
                names.append(f['filename'])

            ok, compile_output, run_cmd = self.compile(lang, names, sub['entry_point'], builddir, workdir)
            if not ok:
                self.store.finish(sid, 'COMPILER-ERROR', None, compile_output, None)
                log.info('s%d: COMPILER-ERROR', sid)
                return

            final, max_cpu, judge_log = 'CORRECT', 0.0, []
            for rank, (name, infile, ansfile) in enumerate(testcase_files(prob)):
                if prob.interactive:
                    verdict, cpu, msg = self.run_interactive(prob, run_cmd, builddir, infile, ansfile, workdir, name)
                else:
                    verdict, cpu, msg = self.run_testcase(prob, run_cmd, builddir, infile, ansfile, outdir, name)
                self.store.add_testcase_result(sid, rank, name, verdict, cpu, msg)
                max_cpu = max(max_cpu, cpu or 0.0)
                if verdict != 'CORRECT':
                    final = verdict
                    judge_log.append(f'{name}: {verdict}: {msg}')
                    break
            self.store.finish(sid, final, max_cpu, compile_output, '\n'.join(judge_log) or None)
            log.info('s%d: %s (max %.2fs)', sid, final, max_cpu)
        except JudgeError as e:
            self.store.finish(sid, 'JUDGE-ERROR', None, None, str(e))
            log.error('s%d: JUDGE-ERROR: %s', sid, e)
        finally:
            kill_leftovers()
            shutil.rmtree(workdir, ignore_errors=True)

    # ------------------------------------------------------------- compile
    def compile(self, lang: Language, names: List[str], entry_point: Optional[str],
                builddir: str, workdir: str) -> Tuple[bool, str, List[str]]:
        c = self.contest
        if lang.id == 'cpp':
            steps = [['g++', '-x', 'c++', '-g', '-O2', '-std=gnu++20', '-static', '-o', 'a.out', *names]]
            run_cmd = ['./a.out']
        elif lang.id == 'py3':
            main = entry_point if entry_point in names else names[0]
            steps = [[PYPY, '-m', 'py_compile', n] for n in names]
            run_cmd = [PYPY, main]
        else:
            raise JudgeError(f'no compile script for language {lang.id}')

        for root, dirs, files in os.walk(builddir):
            for n in [root] + [os.path.join(root, f) for f in files]:
                shutil.chown(n, RUN_USER, RUN_USER)

        log_path = os.path.join(workdir, 'compile.log')
        deadline = time.monotonic() + c.compile_seconds
        ok = True
        note = ''
        with open(log_path, 'wb') as logf:
            for cmd in steps:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    ok, note = False, f'Compilation aborted after {c.compile_seconds} seconds.'
                    break
                p = subprocess.Popen(
                    limited(cmd, cpu=c.compile_seconds + 1, mem=c.memory_bytes, nproc=c.processes,
                            fsize=1 << 30, unlimited_stack=False),
                    stdin=subprocess.DEVNULL, stdout=logf, stderr=logf, cwd=builddir,
                    env=BASE_ENV, start_new_session=True)
                r = wait_procs([p], remaining)[p.pid]
                kill_leftovers()
                if r.wall_killed or r.signal == signal.SIGXCPU or r.cpu > c.compile_seconds:
                    ok, note = False, f'Compilation aborted after {c.compile_seconds} seconds.'
                    break
                if not r.ok:
                    ok = False
                    break
        with open(log_path, 'rb') as f:
            output = f.read(COMPILE_OUTPUT_LIMIT + 1)
        text = output[:COMPILE_OUTPUT_LIMIT].decode('utf-8', errors='replace')
        if len(output) > COMPILE_OUTPUT_LIMIT:
            text += '\n[compiler output truncated]'
        if note:
            text = (text + '\n' + note).strip()
        if ok and lang.id == 'cpp' and not os.path.isfile(os.path.join(builddir, 'a.out')):
            ok = False
            text = (text + '\nCompilation produced no executable.').strip()

        # Lock the build directory: the program may read it but not write to it.
        for root, dirs, files in os.walk(builddir):
            shutil.chown(root, 'root', 'root')
            os.chmod(root, 0o755)
            for f in files:
                path = os.path.join(root, f)
                shutil.chown(path, 'root', 'root')
                os.chmod(path, 0o755 if os.access(path, os.X_OK) else 0o644)
        return ok, text, run_cmd

    # ---------------------------------------------------------------- run
    def _limits(self, prob: Problem) -> Tuple[int, float]:
        tl = prob.time_limit
        cpu_hard = int(math.ceil(tl + max(1.0, 0.1 * tl)))
        # Wall clock only guards against programs that sleep or block; it is
        # generous because the judge shares the machine with the team's PC.
        wall = 2 * tl + 2
        return cpu_hard, wall

    def run_testcase(self, prob: Problem, run_cmd: List[str], builddir: str, infile: str,
                     ansfile: str, outdir: str, name: str) -> Tuple[str, float, str]:
        c = self.contest
        cpu_hard, wall_limit = self._limits(prob)
        outfile = os.path.join(outdir, name + '.out')
        with open(infile, 'rb') as fin, open(outfile, 'wb') as fout:
            p = subprocess.Popen(
                limited(run_cmd, cpu=cpu_hard, mem=c.memory_bytes * ADDRESS_SPACE_FACTOR,
                        nproc=c.processes, fsize=c.output_bytes + 1),
                stdin=fin, stdout=fout, stderr=subprocess.DEVNULL, cwd=builddir,
                env=BASE_ENV, start_new_session=True)
        r = wait_procs([p], wall_limit, watch=[p], rss_limit=c.memory_bytes)[p.pid]
        kill_leftovers()
        try:
            verdict, msg = self._verdict(prob, r, infile, ansfile, outfile)
        finally:
            try:
                os.unlink(outfile)
            except FileNotFoundError:
                pass
        return verdict, r.cpu, msg

    def _memory_exceeded(self, r: ProcResult) -> Optional[str]:
        if r.mem_killed or r.maxrss > self.contest.memory_bytes:
            return f'memory limit exceeded ({r.maxrss / 2 ** 20:.0f} MB)'
        return None

    def _verdict(self, prob: Problem, r: ProcResult, infile: str, ansfile: str, outfile: str) -> Tuple[str, str]:
        tl = prob.time_limit
        if r.wall_killed:
            return 'TIMELIMIT', f'killed after {r.wall:.1f}s wall-clock (cpu {r.cpu:.2f}s)'
        mem = self._memory_exceeded(r)
        if mem:
            return 'RUN-ERROR', mem
        if r.cpu > tl or r.signal == signal.SIGXCPU:
            return 'TIMELIMIT', f'cpu {r.cpu:.2f}s > {tl:g}s'
        size = os.path.getsize(outfile)
        if r.signal == signal.SIGXFSZ or size > self.contest.output_bytes:
            return 'OUTPUT-LIMIT', f'output exceeds {self.contest.output_bytes} bytes'
        if r.signal is not None:
            return 'RUN-ERROR', f'killed by signal {r.signal} ({signal.Signals(r.signal).name})'
        if r.exitcode != 0:
            return 'RUN-ERROR', f'non-zero exit code {r.exitcode}'
        ok, msg = self.validate(prob, infile, ansfile, outfile)
        if ok:
            return 'CORRECT', msg
        if size == 0:
            return 'NO-OUTPUT', 'program produced no output'
        return 'WRONG-ANSWER', msg

    def validate(self, prob: Problem, infile: str, ansfile: str, outfile: str) -> Tuple[bool, str]:
        v = prob.validator
        vtype = v.get('type', 'default')
        if vtype == 'default':
            with open(ansfile, 'rb') as fa, open(outfile, 'rb') as fo:
                return compare_tokens(fa.read(), fo.read(), v.get('float_tolerance'))
        if vtype == 'checker':
            paths = {'in': infile, 'out': outfile, 'ans': ansfile}
            cmd = [prob.checker] + [paths[a] for a in v['args']]
            try:
                r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, timeout=CHECKER_TIMEOUT)
            except subprocess.TimeoutExpired:
                raise JudgeError('output checker timed out')
            msg = r.stdout[:2000].decode('utf-8', errors='replace').strip()
            if r.returncode == 0:
                return True, msg or 'OK'
            if v.get('testlib') and r.returncode == 3:   # testlib _fail: judge error
                raise JudgeError(f'checker failed: {msg}')
            return False, msg or f'checker exit code {r.returncode}'
        if vtype == 'domjudge':
            # DOMjudge output validator: `validator in ans feedbackdir < out`,
            # exit 42 = correct, 43 = wrong (reason in feedbackdir/judgemessage.txt).
            fbdir = tempfile.mkdtemp(prefix='feedback-', dir=os.path.dirname(outfile))
            try:
                try:
                    with open(outfile, 'rb') as fo:
                        r = subprocess.run([prob.checker, infile, ansfile, fbdir], stdin=fo,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           cwd=fbdir, timeout=CHECKER_TIMEOUT)
                except subprocess.TimeoutExpired:
                    raise JudgeError('output validator timed out')
                msg = ''
                try:
                    with open(os.path.join(fbdir, 'judgemessage.txt'), 'rb') as f:
                        msg = f.read(2000).decode('utf-8', errors='replace').strip()
                except FileNotFoundError:
                    pass
            finally:
                shutil.rmtree(fbdir, ignore_errors=True)
            if r.returncode == EXITCODE_AC:
                return True, msg or 'OK'
            if r.returncode == EXITCODE_WA:
                return False, msg or 'rejected by output validator'
            out = r.stdout[:2000].decode('utf-8', errors='replace').strip()
            raise JudgeError(f'output validator exited with code {r.returncode}: {msg or out}')
        raise JudgeError(f'unknown validator type {vtype}')

    def run_interactive(self, prob: Problem, run_cmd: List[str], builddir: str, infile: str,
                        ansfile: str, workdir: str, name: str) -> Tuple[str, float, str]:
        """Connect the program and the interactor through pipes (DOMjudge
        interactive judging; the interactor exits 42 = AC, 43 = WA)."""
        c = self.contest
        tl = prob.time_limit
        cpu_hard, wall_limit = self._limits(prob)
        fbdir = os.path.join(workdir, 'feedback-' + name)
        os.mkdir(fbdir, 0o700)
        interactor = prob.checker
        sol_to_int_r, sol_to_int_w = os.pipe()
        int_to_sol_r, int_to_sol_w = os.pipe()
        procs = []
        try:
            sol = subprocess.Popen(
                limited(run_cmd, cpu=cpu_hard, mem=c.memory_bytes * ADDRESS_SPACE_FACTOR,
                        nproc=c.processes, fsize=c.output_bytes + 1),
                stdin=int_to_sol_r, stdout=sol_to_int_w, stderr=subprocess.DEVNULL, cwd=builddir,
                env=BASE_ENV, start_new_session=True)
            procs.append(sol)
            # SIGPIPE ignored: if the program dies, the interactor sees EOF/EPIPE
            # and reports WA instead of being killed.
            inter = subprocess.Popen(
                ['sh', '-c', 'trap "" PIPE; exec "$0" "$@"', interactor, infile, ansfile, fbdir],
                stdin=sol_to_int_r, stdout=int_to_sol_w, stderr=subprocess.DEVNULL, cwd=fbdir,
                start_new_session=True)
            procs.append(inter)
        except Exception:
            for p in procs:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            raise
        finally:
            for fd in (sol_to_int_r, sol_to_int_w, int_to_sol_r, int_to_sol_w):
                os.close(fd)
        res = wait_procs([sol, inter], wall_limit, watch=[sol], rss_limit=c.memory_bytes)
        kill_leftovers()
        rs, ri = res[sol.pid], res[inter.pid]
        feedback = ''
        try:
            with open(os.path.join(fbdir, 'judgemessage.txt'), 'rb') as f:
                feedback = f.read(2000).decode('utf-8', errors='replace').strip()
        except FileNotFoundError:
            pass

        inter_first = not ri.wall_killed and (rs.wall_killed or ri.finished_at <= rs.finished_at)
        if inter_first and ri.exitcode == EXITCODE_WA:
            return 'WRONG-ANSWER', rs.cpu, feedback or 'rejected by interactor'
        if rs.wall_killed:
            return 'TIMELIMIT', rs.cpu, f'killed after {rs.wall:.1f}s wall-clock (cpu {rs.cpu:.2f}s)'
        mem = self._memory_exceeded(rs)
        if mem:
            return 'RUN-ERROR', rs.cpu, mem
        if rs.cpu > tl or rs.signal == signal.SIGXCPU:
            return 'TIMELIMIT', rs.cpu, f'cpu {rs.cpu:.2f}s > {tl:g}s'
        if rs.signal is not None:
            return 'RUN-ERROR', rs.cpu, f'killed by signal {rs.signal} ({signal.Signals(rs.signal).name})'
        if rs.exitcode != 0:
            return 'RUN-ERROR', rs.cpu, f'non-zero exit code {rs.exitcode}'
        if ri.exitcode == EXITCODE_AC:
            return 'CORRECT', rs.cpu, feedback or 'OK'
        if ri.exitcode == EXITCODE_WA:
            return 'WRONG-ANSWER', rs.cpu, feedback or 'rejected by interactor'
        raise JudgeError(f'interactor exited abnormally (exit {ri.exitcode}, signal {ri.signal}): {feedback}')
