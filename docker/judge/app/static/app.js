// Live updates for the team pages: contest clock, page refresh on changes,
// verdict notifications.
(function () {
  'use strict';

  const clock = document.getElementById('clock');
  let offset = 0;            // server time - local time (seconds)
  let contest = {
    state: clock.dataset.state,
    start: parseFloat(clock.dataset.start) || null,
    end: parseFloat(clock.dataset.end) || null,
  };
  offset = parseFloat(clock.dataset.now) - Date.now() / 1000;

  function fmt(sec) {
    sec = Math.max(0, Math.floor(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return h + ':' + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  }

  function tick() {
    const now = Date.now() / 1000 + offset;
    clock.classList.remove('ended', 'soon');
    if (!contest.start) {
      clock.textContent = '未開始';
    } else if (now < contest.start) {
      clock.textContent = '開始まで ' + fmt(contest.start - now);
      clock.classList.add('soon');
    } else if (now < contest.end) {
      const left = contest.end - now;
      clock.textContent = '残り ' + fmt(left);
      if (left < 3600) clock.classList.add('soon');
    } else {
      clock.textContent = '終了';
      clock.classList.add('ended');
    }
  }
  tick();
  setInterval(tick, 1000);

  // ---- clickable rows ----
  document.addEventListener('click', function (ev) {
    const tr = ev.target.closest('tr[data-href]');
    if (tr && !ev.target.closest('a')) location.href = tr.dataset.href;
  });

  // ---- toasts & notifications ----
  const toasts = document.getElementById('toasts');
  function toast(html, cls, ms) {
    const div = document.createElement('div');
    div.className = 'toast ' + (cls || '');
    div.innerHTML = html;
    toasts.appendChild(div);
    setTimeout(function () { div.remove(); }, ms || 8000);
  }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  const notifyBtn = document.getElementById('notify-btn');
  function notifyEnabled() {
    try { return localStorage.getItem('icpc-notify') === '1' && Notification.permission === 'granted'; }
    catch (e) { return false; }
  }
  if ('Notification' in window && !notifyEnabled()) {
    notifyBtn.hidden = false;
    notifyBtn.addEventListener('click', function () {
      Notification.requestPermission().then(function (perm) {
        if (perm === 'granted') {
          try { localStorage.setItem('icpc-notify', '1'); } catch (e) { /* ignore */ }
          notifyBtn.hidden = true;
          toast('判定結果をブラウザ通知でお知らせします', '', 4000);
        }
      });
    });
  }
  function browserNotify(title, body) {
    if (!notifyEnabled()) return;
    try { new Notification(title, { body: body, tag: title }); } catch (e) { /* ignore */ }
  }

  // ---- live refresh ----
  const live = document.getElementById('live');
  const kbPill = document.getElementById('kb-pill');
  const kbHolder = document.getElementById('kb-holder');
  let version = parseInt(document.body.dataset.version, 10);
  let known = null;          // submission id -> verdict
  let lastHolder = kbHolder.textContent;

  function applyState(st) {
    offset = st.contest.now - Date.now() / 1000;
    // a different contest (after ./icpc use) also needs a full reload
    const stateChanged = contest.state !== st.contest.state || st.contest.id !== clock.dataset.contest;
    contest = { state: st.contest.state, start: st.contest.start, end: st.contest.end };
    clock.dataset.state = contest.state;
    tick();

    const holder = st.keyboard.holder || '空き';
    kbHolder.textContent = holder;
    kbPill.classList.toggle('held', !!st.keyboard.holder);
    if (holder !== lastHolder && known !== null) {
      toast('⌨ キーボード: <b>' + esc(holder) + '</b>', '', 4000);
    }
    lastHolder = holder;

    const next = {};
    st.submissions.forEach(function (s) {
      next[s.id] = s.verdict;
      if (known !== null && known[s.id] == null && s.verdict != null) {
        const cls = s.verdict === 'CORRECT' ? 'correct' : 'incorrect';
        toast('s' + s.id + ' <b>' + esc(s.problem) + '</b>: <span class="result ' + cls + '">' + esc(s.verdict) + '</span>' +
              (s.late ? ' <span class="tag late">時間外</span>' : ''), cls);
        browserNotify('Problem ' + s.problem + ': ' + s.verdict, 'Submission s' + s.id);
      }
    });
    known = next;
    return stateChanged;
  }

  async function refreshPage() {
    try {
      const res = await fetch(location.href, { cache: 'no-store' });
      if (!res.ok) return;
      const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
      const fresh = doc.getElementById('live');
      if (fresh && fresh.innerHTML !== live.innerHTML) live.innerHTML = fresh.innerHTML;
    } catch (e) { /* ignore */ }
  }

  async function poll() {
    for (;;) {
      try {
        const res = await fetch('/team/api/state?since=' + version + '&timeout=25', { cache: 'no-store' });
        if (!res.ok) throw new Error(res.status);
        const st = await res.json();
        const first = known === null;
        const stateChanged = applyState(st);
        if (st.version !== version) {
          version = st.version;
          if (stateChanged && !first) { location.reload(); return; }
          if (!first) await refreshPage();
        }
      } catch (e) {
        await new Promise(function (r) { setTimeout(r, 3000); });
      }
    }
  }
  // the first request (without since) initializes the known verdicts
  fetch('/team/api/state', { cache: 'no-store' }).then(function (r) { return r.json(); })
    .then(function (st) { applyState(st); if (st.version !== version) refreshPage(); version = st.version; })
    .catch(function () { /* ignore */ })
    .finally(poll);
})();
