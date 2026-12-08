// Keyboard page controls (for members who do not use the VSCode extension).
(function () {
  'use strict';
  const input = document.getElementById('kb-name');
  const msg = document.getElementById('kb-msg');
  try { input.value = localStorage.getItem('icpc-kb-name') || ''; } catch (e) { /* ignore */ }
  input.addEventListener('change', function () {
    try { localStorage.setItem('icpc-kb-name', input.value.trim()); } catch (e) { /* ignore */ }
  });

  document.querySelectorAll('[data-kb]').forEach(function (btn) {
    btn.addEventListener('click', async function () {
      const name = input.value.trim();
      if (!name) { msg.textContent = '名前を入力してください'; input.focus(); return; }
      try { localStorage.setItem('icpc-kb-name', name); } catch (e) { /* ignore */ }
      let action = btn.dataset.kb, body = { name: name };
      if (action === 'force') {
        if (!confirm('キーボードを強制的に取りますか？')) return;
        action = 'take';
        body.force = true;
      }
      try {
        const res = await fetch('/keyboard/api/' + action, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        const data = await res.json();
        msg.textContent = res.ok ? '' : (data.error || 'エラー');
      } catch (e) {
        msg.textContent = '通信エラー';
      }
    });
  });
})();
