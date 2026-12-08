// ICPC Keyboard -- one keyboard for the whole team.
//
// The judge server keeps who holds the team's single keyboard.  This
// extension shows it in the status bar, lets members take / release /
// request / give it, and blocks local editing while you do not hold it.
//
// It only becomes active in a workspace that contains `.icpc-contest`
// (the home directory of the team PC container), so it is harmless in other
// projects.
'use strict';

const vscode = require('vscode');
const http = require('http');
const https = require('https');

// Editor input handlers that can be overridden by an extension.  While the
// keyboard is held by someone else, local input is swallowed; otherwise it
// is forwarded to the built-in `default:<id>` handler.  Edits that arrive
// through Live Share do not go through these commands, so syncing and
// saving are not affected.
const INPUT_COMMANDS = ['type', 'replacePreviousChar', 'compositionType', 'paste', 'cut'];
const LOCKABLE_SCHEMES = new Set(['file', 'vscode-remote', 'vsls', 'vscode-vfs']);
const DEFAULT_SERVER = 'http://localhost:8022';

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function httpRequest(base, method, path, body, timeoutMs) {
  return new Promise((resolve, reject) => {
    let url;
    try {
      url = new URL(path, base);
    } catch (e) {
      reject(e);
      return;
    }
    const lib = url.protocol === 'https:' ? https : http;
    const data = body ? Buffer.from(JSON.stringify(body)) : null;
    const headers = data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {};
    const req = lib.request(url, { method, headers, timeout: timeoutMs }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        let json = null;
        try {
          json = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        } catch (e) {
          /* not JSON */
        }
        resolve({ status: res.statusCode, json });
      });
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}

class KeyboardClient {
  constructor(context) {
    this.context = context;
    this.output = vscode.window.createOutputChannel('ICPC Keyboard');
    this.status = vscode.window.createStatusBarItem('icpcKeyboard.status', vscode.StatusBarAlignment.Left, 1000);
    this.status.name = 'ICPC Keyboard';
    this.status.command = 'icpcKeyboard.toggle';
    this.server = null;          // judge URL while active in this window
    this.name = null;
    this.state = null;           // last keyboard snapshot from the server
    this.connected = false;
    this.generation = 0;         // bumps to stop old polling loops
    this.lastEventKey = null;
    this.inputOverrides = [];
    this.overrideFailed = false;
    this.readonlyApplied = new Map();
    this.lastBlockedWarning = 0;
    this.lastBlockedHolder = undefined;
    this.forced = false;
    context.subscriptions.push(this.output, this.status);
  }

  log(msg) {
    this.output.appendLine(`[${new Date().toLocaleTimeString()}] ${msg}`);
  }

  config() {
    return vscode.workspace.getConfiguration('icpcKeyboard');
  }

  get mode() {
    return this.config().get('mode', 'input');
  }

  // True while this member must not edit.
  get locked() {
    return !!(this.server && this.connected && this.state && this.mode !== 'off' &&
      this.state.holder !== this.name);
  }

  // ------------------------------------------------------------ lifecycle
  async start() {
    const gen = ++this.generation;
    const server = await this.detectServer();
    if (gen !== this.generation) return;
    if (!server) {
      this.deactivate();
      return;
    }
    this.server = server;
    this.name = (this.config().get('name') || '').trim() || null;
    this.log(`contest workspace detected; server ${server}, name ${this.name || '(unset)'}`);
    await vscode.commands.executeCommand('setContext', 'icpcKeyboard.active', true);
    this.updateInputOverrides();
    this.render();
    this.poll(gen);
    if (!this.name) {
      this.name = await this.askName();
      this.render();
      this.applyLock();
    }
  }

  deactivate() {
    this.generation++;
    this.server = null;
    this.connected = false;
    this.state = null;
    this.status.hide();
    this.removeInputOverrides();
    vscode.commands.executeCommand('setContext', 'icpcKeyboard.active', false);
    vscode.commands.executeCommand('setContext', 'icpcKeyboard.locked', false);
    this.enforceActiveEditor();
  }

  async detectServer() {
    const override = (this.config().get('serverUrl') || '').trim().replace(/\/+$/, '');
    if (this.forced) return override || DEFAULT_SERVER;
    const folders = vscode.workspace.workspaceFolders || [];
    // A Live Share guest's file system may not be ready right after startup.
    const attempts = folders.some((f) => f.uri.scheme === 'vsls') ? 12 : 1;
    for (let i = 0; i < attempts; i++) {
      for (const folder of folders) {
        try {
          const raw = await vscode.workspace.fs.readFile(vscode.Uri.joinPath(folder.uri, '.icpc-contest'));
          let info = {};
          try {
            info = JSON.parse(Buffer.from(raw).toString('utf8'));
          } catch (e) {
            /* ignore malformed marker */
          }
          return override || String(info.server || DEFAULT_SERVER).replace(/\/+$/, '');
        } catch (e) {
          /* not the contest workspace */
        }
      }
      if (i + 1 < attempts) await sleep(5000);
    }
    return null;
  }

  async askName() {
    const name = await vscode.window.showInputBox({
      title: 'ICPC Keyboard',
      prompt: 'チーム内で表示するあなたの名前（キーボードの持ち主として表示されます）',
      placeHolder: '例: alice',
      ignoreFocusOut: true,
      validateInput: (v) => (!v.trim() ? '名前を入力してください' : v.trim().length > 32 ? '32 文字以内にしてください' : null),
    });
    if (!name || !name.trim()) return this.name;
    await this.config().update('name', name.trim(), vscode.ConfigurationTarget.Global);
    return name.trim();
  }

  async poll(gen) {
    let version = null;
    let delay = 1000;
    while (gen === this.generation) {
      try {
        const query = version === null ? '' : `?since=${version}&timeout=25`;
        const res = await httpRequest(this.server, 'GET', '/keyboard/api/state' + query, null, 40000);
        if (gen !== this.generation) return;
        if (res.status !== 200 || !res.json) throw new Error(`HTTP ${res.status}`);
        version = res.json.version;
        if (!this.connected) {
          this.connected = true;
          this.log(`connected to ${this.server}`);
        }
        this.onState(res.json);
        delay = 1000;
      } catch (e) {
        if (gen !== this.generation) return;
        if (this.connected) this.log(`disconnected: ${e.message}`);
        this.connected = false;
        version = null;
        this.render();
        this.applyLock();
        await sleep(delay);
        delay = Math.min(delay * 2, 10000);
      }
    }
  }

  // ---------------------------------------------------------------- state
  onState(st) {
    const first = this.state === null;
    this.state = st;
    const ev = st.event;
    const key = ev ? `${ev.seq}@${ev.time}` : null;
    if (!first && ev && key !== this.lastEventKey) this.handleEvent(ev, st);
    this.lastEventKey = key;
    this.render();
    this.applyLock();
  }

  handleEvent(ev, st) {
    const me = this.name;
    if (!me) return;
    if (ev.type === 'request' && st.holder === me && ev.actor !== me) {
      vscode.window.showInformationMessage(`⌨ ${ev.actor} がキーボードを要求しています`, '渡す', 'あとで')
        .then((a) => { if (a === '渡す') this.act('give', { to: ev.actor }); });
    } else if (ev.type === 'give' && ev.target === me) {
      vscode.window.showInformationMessage(`⌨ ${ev.actor} からキーボードを受け取りました。編集できます。`);
    } else if (ev.type === 'force-take' && ev.target === me) {
      vscode.window.showWarningMessage(`⌨ ${ev.actor} がキーボードを取りました。編集はロックされます。`);
    }
  }

  render() {
    if (!this.server) {
      this.status.hide();
      return;
    }
    const s = this.status;
    s.backgroundColor = undefined;
    if (!this.connected || !this.state) {
      s.text = '$(debug-disconnect) キーボード: 未接続';
      s.tooltip = `${this.server} に接続できません（ジャッジが起動しているか、Live Share でポートが共有されているか確認してください）`;
    } else {
      const holder = this.state.holder;
      const waiting = (this.state.requests || []).map((r) => r.name);
      if (holder && holder === this.name) {
        s.text = '$(keyboard) キーボード: あなた' + (waiting.length ? `  $(bell) ${waiting.join(', ')}` : '');
        s.tooltip = 'あなたがキーボードを持っています。クリックで離す（待っている人がいればその人に渡ります） — Ctrl+Alt+K';
        if (waiting.length) s.backgroundColor = new vscode.ThemeColor('statusBarItem.warningBackground');
      } else if (holder) {
        const mine = this.name && waiting.includes(this.name);
        s.text = `$(lock) キーボード: ${holder}` + (mine ? '（要求中）' : '');
        s.tooltip = `${holder} がキーボードを使用中です。あなたは編集できません。クリックで要求 / 強制取得`;
        s.backgroundColor = new vscode.ThemeColor('statusBarItem.warningBackground');
      } else {
        s.text = '$(keyboard) キーボード: 空き';
        s.tooltip = '誰もキーボードを持っていません。クリックで取る — Ctrl+Alt+K';
      }
      if (this.mode === 'off') s.tooltip += '（制限なしモード）';
    }
    s.show();
  }

  // ---------------------------------------------------------- enforcement
  applyLock() {
    vscode.commands.executeCommand('setContext', 'icpcKeyboard.locked', this.locked);
    this.enforceActiveEditor();
  }

  updateInputOverrides() {
    if (this.server && this.mode === 'input') this.installInputOverrides();
    else this.removeInputOverrides();
  }

  installInputOverrides() {
    if (this.inputOverrides.length || this.overrideFailed) return;
    for (const id of INPUT_COMMANDS) {
      try {
        this.inputOverrides.push(vscode.commands.registerCommand(id, (args) => this.onInput(id, args)));
      } catch (e) {
        this.overrideFailed = true;
        this.log(`cannot override '${id}': ${e.message}`);
      }
    }
    if (this.overrideFailed) {
      vscode.window.showWarningMessage(
        'ICPC Keyboard: 他の拡張機能（Vim など）がキー入力を処理しているため、入力ロックが効きません。' +
        '設定 icpcKeyboard.mode を "readonly" にするか、その拡張機能を無効にしてください。');
    }
  }

  removeInputOverrides() {
    for (const d of this.inputOverrides) d.dispose();
    this.inputOverrides = [];
  }

  onInput(id, args) {
    if (this.locked) {
      this.blocked();
      return undefined;
    }
    return vscode.commands.executeCommand('default:' + id, args);
  }

  blocked() {
    const holder = this.state && this.state.holder;
    vscode.window.setStatusBarMessage(`$(lock) キーボードは ${holder || '空いています（取ってから入力）'}`, 2500);
    // One pop-up per 5 seconds at most (every keystroke ends up here), but
    // always tell again when the holder has changed.
    const now = Date.now();
    if (now - this.lastBlockedWarning < 5000 && holder === this.lastBlockedHolder) return;
    this.lastBlockedWarning = now;
    this.lastBlockedHolder = holder;
    if (holder) {
      vscode.window.showWarningMessage(`⌨ キーボードは ${holder} が使用中です。`, '要求する', '強制的に取る')
        .then((a) => {
          if (a === '要求する') this.act('request');
          else if (a === '強制的に取る') this.forceTake();
        });
    } else {
      vscode.window.showWarningMessage('⌨ キーボードを取ってから入力してください。', '取る')
        .then((a) => { if (a === '取る') this.act('take'); });
    }
  }

  // "readonly" mode: mark the active editor read-only for this session.
  async enforceActiveEditor() {
    const editor = vscode.window.activeTextEditor;
    if (!editor) return;
    const uri = editor.document.uri;
    if (!LOCKABLE_SCHEMES.has(uri.scheme)) return;
    const want = this.mode === 'readonly' && this.locked;
    const key = uri.toString();
    const current = this.readonlyApplied.get(key) || false;
    if (current === want) return;
    this.readonlyApplied.set(key, want);
    try {
      await vscode.commands.executeCommand(want
        ? 'workbench.action.files.setActiveEditorReadonlyInSession'
        : 'workbench.action.files.resetActiveEditorReadonlyInSession');
    } catch (e) {
      this.log(`readonly toggle failed: ${e.message}`);
    }
  }

  // -------------------------------------------------------------- actions
  async ensureReady() {
    if (!this.server) {
      const pick = await vscode.window.showWarningMessage(
        'このウィンドウはコンテスト環境（チームの PC）ではないため、キーボード管理は無効です。', '有効にする');
      if (pick === '有効にする') await this.connect();
      return false;
    }
    if (!this.name) this.name = await this.askName();
    if (!this.name) return false;
    if (!this.connected) {
      vscode.window.showErrorMessage(`ICPC Keyboard: ${this.server} に接続できません。`);
      return false;
    }
    return true;
  }

  async act(action, extra) {
    if (!(await this.ensureReady())) return;
    try {
      const res = await httpRequest(this.server, 'POST', `/keyboard/api/${action}`,
        Object.assign({ name: this.name }, extra || {}), 10000);
      if (res.status !== 200) {
        vscode.window.showWarningMessage(`ICPC Keyboard: ${(res.json && res.json.error) || 'HTTP ' + res.status}`);
        if (res.json && res.json.state) this.onState(res.json.state);
        return;
      }
      this.onState(res.json);
    } catch (e) {
      vscode.window.showErrorMessage(`ICPC Keyboard: ${this.server} に接続できません (${e.message})`);
    }
  }

  async toggle() {
    if (!(await this.ensureReady())) return;
    const holder = this.state.holder;
    if (holder === this.name) return this.act('release');
    if (!holder) return this.act('take');
    const requested = (this.state.requests || []).some((r) => r.name === this.name);
    const items = [
      { id: 'request', label: '$(bell) 要求する', description: `${holder} に通知します` },
      { id: 'force', label: '$(warning) 強制的に取る', description: '相手が離し忘れているときなど' },
    ];
    if (requested) items.push({ id: 'cancel', label: '$(close) 要求を取り消す' });
    const pick = await vscode.window.showQuickPick(items, { title: `キーボードは ${holder} が使用中です` });
    if (!pick) return;
    if (pick.id === 'request') return this.act('request');
    if (pick.id === 'force') return this.forceTake();
    if (pick.id === 'cancel') return this.act('cancel');
  }

  async forceTake() {
    if (!(await this.ensureReady())) return;
    const holder = this.state.holder;
    if (holder && holder !== this.name) {
      const ok = await vscode.window.showWarningMessage(
        `${holder} からキーボードを強制的に取りますか？`, { modal: true }, '取る');
      if (ok !== '取る') return;
    }
    return this.act('take', { force: true });
  }

  async give() {
    if (!(await this.ensureReady())) return;
    if (this.state.holder !== this.name) {
      vscode.window.showInformationMessage('キーボードを持っていません。');
      return;
    }
    const items = (this.state.requests || []).map((r) => ({ label: r.name, description: '要求中' }));
    items.push({ label: '$(edit) 名前を入力…', other: true });
    const pick = await vscode.window.showQuickPick(items, { title: '誰にキーボードを渡しますか？' });
    if (!pick) return;
    let to = pick.label;
    if (pick.other) {
      to = await vscode.window.showInputBox({ prompt: '渡す相手の名前' });
      if (!to || !to.trim()) return;
      to = to.trim();
    }
    return this.act('give', { to });
  }

  async connect() {
    this.forced = true;
    await this.start();
  }

  async setName() {
    const name = await vscode.window.showInputBox({
      title: 'ICPC Keyboard', prompt: 'チーム内で表示するあなたの名前', value: this.name || '',
      validateInput: (v) => (!v.trim() ? '名前を入力してください' : v.trim().length > 32 ? '32 文字以内にしてください' : null),
    });
    if (!name) return;
    if (this.state && this.state.holder === this.name && this.name !== name.trim()) {
      vscode.window.showWarningMessage('キーボードを持ったまま名前を変えると、新しい名前では編集できません。先にキーボードを離してください。');
      return;
    }
    await this.config().update('name', name.trim(), vscode.ConfigurationTarget.Global);
  }

  openWeb() {
    vscode.env.openExternal(vscode.Uri.parse((this.server || DEFAULT_SERVER) + '/team'));
  }

  onConfigChanged(e) {
    if (!e.affectsConfiguration('icpcKeyboard')) return;
    if (e.affectsConfiguration('icpcKeyboard.serverUrl')) {
      this.start();
      return;
    }
    this.name = (this.config().get('name') || '').trim() || null;
    this.updateInputOverrides();
    this.render();
    this.applyLock();
  }
}

let client = null;

function activate(context) {
  client = new KeyboardClient(context);
  const reg = (id, fn) => context.subscriptions.push(vscode.commands.registerCommand(id, fn));
  reg('icpcKeyboard.toggle', () => client.toggle());
  reg('icpcKeyboard.take', () => client.act('take'));
  reg('icpcKeyboard.release', () => client.act('release'));
  reg('icpcKeyboard.request', () => client.act('request'));
  reg('icpcKeyboard.cancelRequest', () => client.act('cancel'));
  reg('icpcKeyboard.forceTake', () => client.forceTake());
  reg('icpcKeyboard.give', () => client.give());
  reg('icpcKeyboard.setName', () => client.setName());
  reg('icpcKeyboard.connect', () => client.connect());
  reg('icpcKeyboard.openWeb', () => client.openWeb());
  reg('icpcKeyboard.showLog', () => client.output.show());
  reg('icpcKeyboard.blocked', () => client.blocked());
  context.subscriptions.push(
    vscode.window.onDidChangeActiveTextEditor(() => client.enforceActiveEditor()),
    vscode.workspace.onDidChangeConfiguration((e) => client.onConfigChanged(e)),
    vscode.workspace.onDidChangeWorkspaceFolders(() => client.start()),
    { dispose: () => client.deactivate() },
  );
  client.start();
}

function deactivate() {
  if (client) client.deactivate();
}

module.exports = { activate, deactivate };
