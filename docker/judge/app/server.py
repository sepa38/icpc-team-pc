"""Mock contest server for a single team.

* DOMjudge-compatible REST API (the subset used by the official `submit`
  command-line client) under /api and /api/v4
* Team web interface: /team (own submissions and score row), problemset,
  printouts
* "Keyboard" token for the team (/keyboard, /keyboard/api/...)
* Admin API for `judgectl` (/admin/api/..., token protected)

The server runs one contest at a time: the one selected with `judgectl use`
(STATE_DIR/active-contest).  Each contest keeps its own state database, so
switching contests (which restarts the server) keeps all submissions.
"""
import base64
import binascii
import io
import logging
import os
import re
import secrets
import shutil
import sys
import threading
import time
import zipfile
from datetime import datetime
from typing import Any, Dict, Optional

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, url_for  # noqa: E402

import checkers  # noqa: E402
from contest import DEFAULT_CONTEST, Contest, available  # noqa: E402
from judging import Judger, testcase_files  # noqa: E402
from keyboard import Keyboard, KeyboardError  # noqa: E402
from store import PENALTY_VERDICTS, Notifier, Store  # noqa: E402

log = logging.getLogger('server')

STATE_DIR = os.environ.get('JUDGE_STATE_DIR', '/var/lib/judge')
SAMPLES_DIR = os.environ.get('SAMPLES_DIR', '/srv/samples')
VSIX_PATH = os.environ.get('KEYBOARD_VSIX', '/opt/judge/downloads/icpc-keyboard.vsix')
ADMIN_TOKEN_PATH = os.path.join(STATE_DIR, 'admin-token')
SELECTED_CONTEST_PATH = os.path.join(STATE_DIR, 'active-contest')
SAMPLES_MARKER_PATH = os.path.join(STATE_DIR, 'samples-contest')   # whose samples are in SAMPLES_DIR
FILENAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9+._-]*$')
MAX_PRINT_BYTES = 256 * 1024
LONGPOLL_MAX = 25.0


# ============================================================== contests
def selected_contest() -> str:
    """The contest chosen with `judgectl use` (default: DEFAULT_CONTEST)."""
    contests = available()
    if not contests:
        sys.exit('no contest is installed')
    try:
        with open(SELECTED_CONTEST_PATH) as f:
            cid = f.read().strip()
    except FileNotFoundError:
        cid = ''
    if cid in contests:
        return cid
    return DEFAULT_CONTEST if DEFAULT_CONTEST in contests else next(iter(contests))


def db_path(cid: str) -> str:
    return os.path.join(STATE_DIR, f'{cid}.sqlite3')


C = Contest.load(available()[selected_contest()])
notifier = Notifier()
store = Store(db_path(C.id), C, notifier)
os.chmod(db_path(C.id), 0o600)
keyboard = Keyboard(store, notifier)
judger = Judger(store, C)
checker_errors: Dict[str, str] = {}   # label -> why its special judge is unusable

app = Flask(__name__, template_folder=os.path.join(APP_DIR, 'templates'),
            static_folder=os.path.join(APP_DIR, 'static'))
app.json.ensure_ascii = False
app.json.sort_keys = False


# ============================================================== formatting
def iso(ts: Optional[float]) -> Optional[str]:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec='milliseconds')


def reltime(seconds: float) -> str:
    sign = '-' if seconds < 0 else ''
    seconds = abs(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f'{sign}{int(h)}:{int(m):02d}:{s:06.3f}'


@app.template_filter('hm')
def fmt_hm(ts: Optional[float]) -> str:
    return '' if ts is None else time.strftime('%H:%M', time.localtime(ts))


@app.template_filter('hms')
def fmt_hms(ts: Optional[float]) -> str:
    return '' if ts is None else time.strftime('%H:%M:%S', time.localtime(ts))


@app.template_filter('datetime')
def fmt_datetime(ts: Optional[float]) -> str:
    return '' if ts is None else time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))


@app.template_filter('duration')
def fmt_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return ''
    seconds = int(seconds)
    return f'{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}'


def contest_minute(ts: float) -> Optional[int]:
    start, _ = store.contest_times()
    return None if start is None else int((ts - start) // 60)


# ============================================================== view models
def contest_info(now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    start, end = store.contest_times()
    return {'id': C.id, 'state': store.contest_state(now), 'start': start, 'end': end, 'now': now,
            'name': C.name, 'brand': C.brand, 'brand_sub': C.brand_sub, 'notice': C.notice,
            'duration': C.duration, 'credits': C.credits}


def result_class(verdict: Optional[str]) -> str:
    if verdict is None:
        return 'pending'
    if verdict == 'CORRECT':
        return 'correct'
    if verdict == 'TOO-LATE':
        return 'toolate'
    return 'incorrect'


def submission_view(s) -> Dict[str, Any]:
    prob = C.problem(s['problem'])
    verdict = s['verdict'] if s['status'] == 'done' else None
    return {
        'id': s['id'], 'time': s['submit_time'], 'minute': contest_minute(s['submit_time']),
        'problem': s['problem'], 'problem_name': prob.name if prob else '', 'color': prob.color if prob else '#888',
        'language': s['language'], 'late': bool(s['late']), 'status': s['status'],
        'verdict': verdict, 'result': verdict or ('JUDGING' if s['status'] == 'judging' else 'PENDING'),
        'result_class': result_class(verdict),
    }


def page_context(**extra) -> Dict[str, Any]:
    ctx = {'contest': contest_info(), 'problems': C.problems, 'kb': keyboard.snapshot(),
           'version': notifier.version, 'team': C.team}
    ctx.update(extra)
    return ctx


def state_json() -> Dict[str, Any]:
    subs = store.submissions()
    return {
        'version': notifier.version,
        'contest': contest_info(),
        'keyboard': keyboard.snapshot(),
        'submissions': [{'id': s['id'], 'problem': s['problem'], 'late': bool(s['late']),
                         'verdict': s['verdict'] if s['status'] == 'done' else None} for s in subs],
        'printouts': len(store.printouts()),
    }


# ============================================================ team web UI
@app.route('/')
def index():
    return redirect(url_for('team_home'))


@app.route('/team')
def team_home():
    subs = [submission_view(s) for s in reversed(store.submissions())]
    return render_template('team.html', **page_context(
        page='home', submissions=subs, score=store.score(),
        usage=store.keyboard_usage(time.time())))


@app.route('/team/submission/<int:sid>')
def team_submission(sid: int):
    s = store.submission(sid)
    if s is None:
        abort(404)
    files = [{'name': f['filename'], 'text': f['content'].decode('utf-8', errors='replace')}
             for f in store.submission_files(sid)]
    return render_template('submission.html', **page_context(
        page='home', sub=submission_view(s), files=files, entry_point=s['entry_point'],
        compile_output=s['compile_output'] if s['status'] == 'done' else None,
        penalty=(s['verdict'] in PENALTY_VERDICTS)))


@app.route('/team/problems')
def team_problems():
    probs = []
    if store.started():
        for p in C.problems:
            probs.append({'p': p, 'type': 'pass-fail, interactive' if p.interactive else 'pass-fail',
                          'has_samples': p.samples > 0})
    return render_template('problems.html', **page_context(page='problems', probs=probs,
                                                           memory_gb=C.memory_bytes // (1024 ** 3)))


@app.route('/team/problemset.pdf')
def team_problemset_pdf():
    if not store.started():
        abort(404)
    return send_file(C.problems_pdf, mimetype='application/pdf', download_name='problems.pdf')


@app.route('/team/problems/<label>/statement')
def team_problem_statement(label: str):
    p = C.problem(label)
    if p is None or not store.started():
        abort(404)
    return redirect(url_for('team_problemset_pdf') + f'#page={p.page}')


@app.route('/team/problems/<label>/samples.zip')
def team_problem_samples(label: str):
    p = C.problem(label)
    if p is None or not store.started() or p.samples <= 0:
        abort(404)
    return send_file(io.BytesIO(samples_zip(p)), mimetype='application/zip',
                     download_name=f'samples-{p.label}.zip')


@app.route('/team/printouts')
def team_printouts():
    return render_template('printouts.html', **page_context(page='printouts', printouts=store.printouts()))


@app.route('/team/printouts/<int:pid>')
def team_printout(pid: int):
    pr = store.printout(pid)
    if pr is None:
        abort(404)
    text = pr['content'].decode('utf-8', errors='replace')
    return render_template('printout.html', **page_context(page='printouts', pr=pr, lines=text.splitlines()))


@app.route('/team/printouts/<int:pid>/raw')
def team_printout_raw(pid: int):
    pr = store.printout(pid)
    if pr is None:
        abort(404)
    return app.response_class(pr['content'], mimetype='text/plain; charset=utf-8')


@app.route('/keyboard')
def keyboard_page():
    log_rows = store.keyboard_log(100)
    return render_template('keyboard.html', **page_context(
        page='keyboard', log=log_rows, usage=store.keyboard_usage(time.time())))


@app.route('/downloads/icpc-keyboard.vsix')
def download_vsix():
    if not os.path.exists(VSIX_PATH):
        abort(404)
    return send_file(VSIX_PATH, mimetype='application/octet-stream', download_name='icpc-keyboard.vsix')


@app.route('/team/api/state')
def team_api_state():
    since = request.args.get('since', type=int)
    if since is not None:
        timeout = min(request.args.get('timeout', LONGPOLL_MAX, type=float), LONGPOLL_MAX)
        notifier.wait_for(lambda: notifier.version != since, timeout)
    return jsonify(state_json())


# ======================================================== keyboard token API
@app.route('/keyboard/api/state')
def keyboard_api_state():
    since = request.args.get('since', type=int)
    timeout = min(request.args.get('timeout', LONGPOLL_MAX, type=float), 55.0)
    return jsonify(keyboard.wait(since, timeout))


@app.route('/keyboard/api/<action>', methods=['POST'])
def keyboard_api_action(action: str):
    body = request.get_json(silent=True) or request.form
    try:
        if action == 'take':
            snap = keyboard.take(body.get('name'), force=bool(body.get('force')))
        elif action == 'release':
            snap = keyboard.release(body.get('name'))
        elif action == 'request':
            snap = keyboard.request(body.get('name'))
        elif action == 'cancel':
            snap = keyboard.cancel(body.get('name'))
        elif action == 'give':
            snap = keyboard.give(body.get('name'), body.get('to'))
        else:
            abort(404)
    except KeyboardError as e:
        return jsonify({'error': e.message, 'state': keyboard.snapshot()}), e.status
    return jsonify(snap)


# ====================================================== DOMjudge-style API
def api_route(rule: str, **options):
    def decorator(f):
        for prefix in ('/api', '/api/v4'):
            app.add_url_rule(prefix + rule, endpoint=f'{f.__name__}{prefix.replace("/", "_")}',
                             view_func=f, **options)
        return f
    return decorator


def api_error(code: int, message: str):
    resp = jsonify({'code': code, 'message': message})
    resp.status_code = code
    if code == 401:
        resp.headers['WWW-Authenticate'] = 'Basic realm="Secured Area"'
    return resp


def authenticated() -> bool:
    auth = request.authorization
    return bool(auth and auth.username == C.team['login'] and auth.password == C.team['password'])


def contest_json() -> Dict[str, Any]:
    start, end = store.contest_times()
    return {
        'id': C.id, 'shortname': C.shortname, 'name': C.name, 'formal_name': C.name,
        'start_time': iso(start), 'end_time': iso(end),
        'duration': reltime(C.duration), 'scoreboard_freeze_duration': None,
        'penalty_time': C.penalty_minutes,
        # As in DOMjudge this is a contest setting, not the clock: before the
        # start the problem list is simply empty for teams.
        'allow_submit': True,
        'warning_message': None,
    }


def submission_json(s) -> Dict[str, Any]:
    start, _ = store.contest_times()
    return {
        'id': str(s['id']), 'externalid': None,
        'language_id': s['language'], 'problem_id': s['problem'], 'team_id': C.team['id'],
        'time': iso(s['submit_time']),
        'contest_time': reltime(s['submit_time'] - start) if start is not None else None,
        'entry_point': s['entry_point'],
        'files': [{'href': f'contests/{C.id}/submissions/{s["id"]}/files', 'mime': 'application/zip'}],
    }


@api_route('')
@api_route('/')
@api_route('/info')
def api_info():
    return jsonify({'api_version': 4, 'domjudge_version': '9.0.1 (compatible mock)',
                    'environment': 'prod', 'doc_url': None})


@api_route('/user')
def api_user():
    if not authenticated():
        return api_error(401, 'Unauthorized')
    return jsonify({'id': C.team['login'], 'username': C.team['login'], 'name': C.team['name'],
                    'team_id': C.team['id'], 'roles': ['team']})


@api_route('/contests')
def api_contests():
    return jsonify([contest_json()])


@api_route('/contests/<cid>')
def api_contest(cid: str):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    return jsonify(contest_json())


@api_route('/contests/<cid>/languages')
def api_languages(cid: str):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    return jsonify([{'id': l.id, 'name': l.name, 'extensions': l.extensions,
                     'filter_compiler_files': True, 'allow_judge': True, 'time_factor': 1.0,
                     'entry_point_required': l.entry_point_required,
                     'entry_point_name': 'Main file' if l.entry_point_required else None}
                    for l in C.languages])


@api_route('/contests/<cid>/problems')
def api_problems(cid: str):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    if not store.started():
        return jsonify([])   # problems are hidden from teams before the start
    return jsonify([{'id': p.id, 'label': p.label, 'short_name': p.id, 'name': p.name,
                     'ordinal': p.ordinal, 'rgb': p.color, 'time_limit': p.time_limit,
                     'test_data_count': len(testcase_files(p)), 'externalid': p.id}
                    for p in C.problems])


@api_route('/contests/<cid>/submissions', methods=['GET'])
def api_submissions(cid: str):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    if not authenticated():
        return api_error(401, 'Unauthorized')
    return jsonify([submission_json(s) for s in store.submissions()])


@api_route('/contests/<cid>/submissions/<int:sid>', methods=['GET'])
def api_submission(cid: str, sid: int):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    if not authenticated():
        return api_error(401, 'Unauthorized')
    s = store.submission(sid)
    if s is None:
        return api_error(404, f'Submission {sid} not found')
    return jsonify(submission_json(s))


@api_route('/contests/<cid>/submissions', methods=['POST'])
def api_submit(cid: str):
    if cid != C.id:
        return api_error(404, f"Contest '{cid}' not found")
    if not authenticated():
        return api_error(401, 'Unauthorized')
    now = time.time()
    state = store.contest_state(now)
    if state not in ('running', 'ended'):
        return api_error(403, 'The contest has not started yet.')
    late = state == 'ended'

    form = request.form
    prob = C.problem(form.get('problem') or form.get('problem_id'))
    if prob is None:
        return api_error(400, f"Problem '{form.get('problem') or form.get('problem_id')}' not found")
    lang = C.language(form.get('language') or form.get('language_id'))
    if lang is None:
        return api_error(400, f"Language '{form.get('language') or form.get('language_id')}' not found")

    uploads = request.files.getlist('code[]') or request.files.getlist('code')
    if not uploads:
        return api_error(400, 'No files specified.')
    files, total = [], 0
    for up in uploads:
        name = os.path.basename(up.filename or '')
        if not FILENAME_RE.match(name):
            return api_error(400, f"Invalid filename '{name}': filenames must start with an alphanumerical "
                                  "character and may contain only alphanumerical characters and +._-")
        content = up.read()
        total += len(content)
        files.append((name, content))
    names = [n for n, _ in files]
    if len(set(names)) != len(names):
        return api_error(400, 'Duplicate filenames in submission.')
    if total > C.source_bytes:
        return api_error(400, f'Submission file(s) are larger than {C.source_bytes // 1024} kB.')

    entry_point = form.get('entry_point') or None
    if lang.entry_point_required:
        entry_point = entry_point or names[0]
        if entry_point not in names:
            return api_error(400, f"Entry point '{entry_point}' is not one of the submitted files.")

    status, verdict = 'queued', None
    if late and not C.judge_after_end:
        status, verdict = 'done', 'TOO-LATE'
    sid = store.add_submission(prob.label, lang.id, entry_point, files, now, late, status, verdict)
    judger.notify()
    log.info('submission s%d: problem %s, language %s, files %s%s', sid, prob.label, lang.id, names,
             ' (late)' if late else '')
    return jsonify(submission_json(store.submission(sid)))


@api_route('/printing/team', methods=['POST'])
def api_print():
    if not authenticated():
        return api_error(401, 'Unauthorized')
    data = request.form if request.form else (request.get_json(silent=True) or {})
    name = os.path.basename(str(data.get('original_name') or 'untitled'))
    try:
        content = base64.b64decode(data.get('file_contents') or '', validate=False)
    except (binascii.Error, ValueError):
        return api_error(400, 'file_contents must be base64 encoded')
    if len(content) > MAX_PRINT_BYTES:
        return api_error(400, f'File too large to print (max {MAX_PRINT_BYTES // 1024} kB).')
    pid = store.add_printout(name, data.get('language') or None, content)
    log.info('printout p%d: %s (%d bytes)', pid, name, len(content))
    return jsonify({'success': True, 'output': f'Print job {pid} was sent to the printer.'})


# =================================================================== admin
def admin_token() -> str:
    if not os.path.exists(ADMIN_TOKEN_PATH):
        fd = os.open(ADMIN_TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_hex(24))
    with open(ADMIN_TOKEN_PATH) as f:
        return f.read().strip()


ADMIN_TOKEN = admin_token()


def require_admin():
    if not secrets.compare_digest(request.headers.get('X-Admin-Token', ''), ADMIN_TOKEN):
        abort(403)


@app.route('/admin/api/status')
def admin_status():
    require_admin()
    info = contest_info()
    subs = store.submissions()
    return jsonify({'contest': info, 'missing': C.missing(), 'checker_errors': checker_errors,
                    'score': store.score(), 'keyboard': keyboard.snapshot(),
                    'submissions': [dict(submission_view(s), max_runtime=s['max_runtime'],
                                         judge_log=s['judge_log']) for s in subs],
                    'usage': store.keyboard_usage(time.time())})


@app.route('/admin/api/start', methods=['POST'])
def admin_start():
    require_admin()
    body = request.get_json(silent=True) or {}
    at = float(body.get('at') or time.time())
    duration = body.get('duration_minutes')
    if store.started() and not body.get('force'):
        return jsonify({'error': 'The contest has already started (use reset first).'}), 409
    store.schedule_start(at, int(float(duration) * 60) if duration else None)
    return jsonify(contest_info())


@app.route('/admin/api/end', methods=['POST'])
def admin_end():
    require_admin()
    if store.contest_state() != 'running':
        return jsonify({'error': 'The contest is not running.'}), 409
    store.end_now()
    return jsonify(contest_info())


@app.route('/admin/api/reset', methods=['POST'])
def admin_reset():
    require_admin()
    store.reset()
    keyboard.reset()
    clear_samples()
    set_samples_contest('')
    return jsonify(contest_info())


@app.route('/admin/api/contests')
def admin_contests():
    require_admin()
    return jsonify({'active': C.id, 'selected': selected_contest(),
                    'contests': [{'id': cid, 'name': c.name, 'ready': not c.missing()}
                                 for cid, c in ((cid, Contest.load(path)) for cid, path in available().items())]})


@app.route('/admin/api/use', methods=['POST'])
def admin_use():
    """Select the contest to serve.  It takes effect when the server restarts
    (`./icpc use` restarts the judge container)."""
    require_admin()
    body = request.get_json(silent=True) or {}
    cid = str(body.get('contest') or '')
    contests = available()
    if cid not in contests:
        return jsonify({'error': f"unknown contest '{cid}' (available: {', '.join(contests)})"}), 404
    missing = Contest.load(contests[cid]).missing()
    if missing:
        return jsonify({'error': f"{cid} is not ready ({', '.join(missing[:3])}{' ...' if len(missing) > 3 else ''} "
                                 f"missing): run ./icpc fetch {cid}"}), 409
    if cid != C.id and store.contest_state() == 'running' and not body.get('force'):
        _, end = store.contest_times()
        return jsonify({'error': f'{C.name} is running until {fmt_hms(end)}. '
                                 'End it first (./icpc end) or use --force.'}), 409
    tmp = SELECTED_CONTEST_PATH + '.tmp'
    with open(tmp, 'w') as f:
        f.write(cid + '\n')
    os.replace(tmp, SELECTED_CONTEST_PATH)
    return jsonify({'contest': cid, 'name': Contest.load(contests[cid]).name, 'active': C.id})


@app.route('/admin/api/rejudge', methods=['POST'])
def admin_rejudge():
    require_admin()
    body = request.get_json(silent=True) or {}
    ids = body.get('ids') or []
    done = [int(i) for i in ids if store.rejudge(int(i))]
    judger.notify()
    return jsonify({'rejudged': done})


@app.route('/admin/api/submission/<int:sid>')
def admin_submission(sid: int):
    require_admin()
    s = store.submission(sid)
    if s is None:
        abort(404)
    return jsonify({'submission': dict(s), 'testcases': [dict(r) for r in store.testcase_results(sid)],
                    'files': [f['filename'] for f in store.submission_files(sid)]})


# ============================================================== samples
def clear_samples() -> None:
    if not os.path.isdir(SAMPLES_DIR):
        return
    for entry in os.listdir(SAMPLES_DIR):
        path = os.path.join(SAMPLES_DIR, entry)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.unlink(path)


def samples_zip(p) -> bytes:
    """samples-<label>.zip as DOMjudge serves it: 1.in, 1.ans, 2.in, ... at the
    top level.  The bytes depend only on the data (fixed timestamps), so the
    copy in the team's home can be recognised as unmodified."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for i, (_, infile, ansfile) in enumerate(testcase_files(p)[:p.samples], 1):
            for src, name in ((infile, f'{i}.in'), (ansfile, f'{i}.ans')):
                info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3                  # Unix, so that the mode below is used
                info.external_attr = 0o100644 << 16
                with open(src, 'rb') as f:
                    zf.writestr(info, f.read())
    return buf.getvalue()


def publish_samples() -> None:
    """Copy the sample data to the shared volume (mounted read-only at
    ~/samples on the team PC) once the contest has started.

    For contests with sample_zips_in_home, samples-<label>.zip also goes to
    SAMPLES_DIR/.home/, which the team PC's icpc-home-sync copies into the
    team's home directory."""
    clear_samples()
    os.makedirs(SAMPLES_DIR, exist_ok=True)
    if C.sample_zips_in_home:
        home = os.path.join(SAMPLES_DIR, '.home')
        os.makedirs(home, mode=0o755, exist_ok=True)
        for p in C.problems:
            if p.interactive or p.samples <= 0:      # DOMjudge has no samples zip for these
                continue
            target = os.path.join(home, f'samples-{p.label}.zip')
            tmp = os.path.join(home, f'.samples-{p.label}.zip.tmp')
            with open(tmp, 'wb') as f:
                f.write(samples_zip(p))
            os.chmod(tmp, 0o644)
            os.replace(tmp, target)
    for p in C.problems:
        dst = os.path.join(SAMPLES_DIR, p.label)
        os.makedirs(dst, mode=0o755, exist_ok=True)
        if p.interactive:
            with open(os.path.join(dst, 'README.txt'), 'w') as f:
                f.write('Problem %s is an interactive problem: there are no sample files.\n'
                        'See the sample interaction in the problem statement.\n' % p.label)
        for i, (_, infile, ansfile) in enumerate(testcase_files(p)[:p.samples], 1):
            for src, ext in ((infile, 'in'), (ansfile, 'ans')):
                target = os.path.join(dst, f'{i}.{ext}')
                shutil.copyfile(src, target)
                os.chmod(target, 0o644)
    log.info('samples published to %s', SAMPLES_DIR)


def samples_contest() -> Optional[str]:
    """The contest whose samples are in SAMPLES_DIR ('' for none, None if unknown)."""
    try:
        with open(SAMPLES_MARKER_PATH) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


def set_samples_contest(cid: str) -> None:
    with open(SAMPLES_MARKER_PATH, 'w') as f:
        f.write(cid + '\n')


def contest_watcher() -> None:
    """Publish/clear samples and wake up pages when the contest state changes."""
    last_state = None
    while True:
        try:
            state = store.contest_state()
            want = C.id if state in ('running', 'ended') else ''
            if samples_contest() != want:
                if want:
                    publish_samples()
                else:
                    clear_samples()
                set_samples_contest(want)
            if state != last_state:
                if last_state is not None:
                    log.info('contest state: %s -> %s', last_state, state)
                    notifier.bump()
                last_state = state
        except Exception:
            log.exception('contest watcher failed')
        time.sleep(0.5)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    missing = C.missing()
    if missing:
        log.error('contest %s is not ready: %s missing (run ./icpc fetch %s)', C.id, ', '.join(missing), C.id)
    checker_errors.update(checkers.compile_all(C))
    judger.start()
    threading.Thread(target=contest_watcher, name='contest-watcher', daemon=True).start()
    from waitress import serve
    log.info('serving on :80 (contest %s)', C.id)
    serve(app, host='0.0.0.0', port=int(os.environ.get('PORT', '80')), threads=48,
          channel_timeout=120, ident='judge')


if __name__ == '__main__':
    main()
