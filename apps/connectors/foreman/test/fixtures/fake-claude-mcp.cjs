// A fake `claude` for a job of `foreman watch`. SYNTHETIC. It does what the docs
// of Claude Code say for `--mcp-config` with a `headersHelper`: it runs the
// helper in a shell, from its folder, with the address of the server in the
// environment, and it sends the header. Then it claims the task of its prompt.
// It records its arguments, its environment and its prompt, so a test can look
// for a token there. It never records the header.
const fs = require('fs');
const cp = require('child_process');
const http = require('http');
const a = process.argv.slice(2);
const val = (f) => { const i = a.indexOf(f); return i >= 0 ? a[i + 1] : null; };
if (a[0] === '--version') { console.log('9.9.9 (Fake Claude)'); process.exit(0); }
if (a[0] === 'auth') { console.log(JSON.stringify({ loggedIn: true, email: 'secret@example.invalid' })); process.exit(0); }
// FORGE-STEER: the background start and its stop. `bg.json` beside the record file picks the behaviour.
const path = require('path');
const bgHome = () => path.join(process.env.CLAUDE_CONFIG_DIR, 'jobs');
const bgSet = () => { try { return JSON.parse(fs.readFileSync(path.join(path.dirname(process.env.FAKE_RECORD), 'bg.json'), 'utf8')); } catch { return {}; } };
/** A file that changes shows its old or its new content to a reader, and never a half. */
const whole = (f, o) => { fs.writeFileSync(`${f}.new`, JSON.stringify(o)); fs.renameSync(`${f}.new`, f); };
if (a[0] === 'stop') {
  fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ stop: a[1] }) + '\n');
  if (bgSet().stopFails) process.exit(1);
  try { const f = path.join(bgHome(), a[1], 'state.json'); whole(f, { ...JSON.parse(fs.readFileSync(f, 'utf8')), state: 'stopped' }); } catch { /* no such session */ }
  process.exit(0);
}
function background(prompt) {
  const set = bgSet();
  fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ argv: a, prompt, cwd: process.cwd(), bg: true }) + '\n');
  if (set.startError) { console.error(set.startError); process.exit(1); }
  if (set.untrusted) { console.error('Workspace not trusted. Run `claude` once and accept the trust prompt.'); process.exit(1); }
  if (set.delayMs) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, set.delayMs);
  const id = require('crypto').randomBytes(4).toString('hex');
  const dir = path.join(bgHome(), id);
  fs.mkdirSync(dir, { recursive: true });
  const transcript = path.join(dir, 'transcript.jsonl');
  fs.writeFileSync(transcript, JSON.stringify({ type: 'permission-mode', permissionMode: set.mode || 'acceptEdits' }) + '\n');
  fs.writeFileSync(path.join(dir, 'state.json'), JSON.stringify({ state: set.state || 'done', sessionId: id + '-0000-4000-8000-000000000000', bridgeSessionId: 'cse_01Abcdefgh' + id, linkScanPath: transcript, output: { result: set.result || 'reply of the session' } }));
  console.log('backgrounded \u00b7 ' + id + ' \u00b7 fake');
  process.exit(0);
}
const out = (o) => fs.writeSync(1, JSON.stringify(o) + '\n');
let prompt = '';
process.stdin.on('data', (d) => { prompt += d; });
process.stdin.on('end', () => {
  if (a.includes('--bg')) return background(prompt);
  const rec = { argv: a, env: process.env, prompt, cwd: process.cwd(), at: Date.now() };
  out({ type: 'system', subtype: 'init', session_id: val('--resume') || val('--session-id') || 'sess', ...(process.env.FAKE_INIT_MODE ? { permissionMode: process.env.FAKE_INIT_MODE } : {}) });
  const file = val('--mcp-config');
  const done = (status, refused) => {
    fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ ...rec, status, refused }) + '\n');
    if (process.env.FAKE_MODE === 'HANG') { setInterval(() => {}, 1000); return; }
    out({ type: 'result', is_error: false, result: `status ${status}`, session_id: 'sess' });
  };
  if (!file) return done(null, null);
  const conf = JSON.parse(fs.readFileSync(file, 'utf8')).mcpServers.metorite;
  const r = cp.spawnSync(conf.headersHelper, { shell: true, encoding: 'utf8', timeout: 10000, windowsHide: true, env: { ...process.env, CLAUDE_CODE_MCP_SERVER_NAME: 'metorite', CLAUDE_CODE_MCP_SERVER_URL: conf.url } });
  let headers = {};
  try { headers = JSON.parse(r.stdout); } catch { /* the status says it */ }
  const task = /on task ([0-9a-f-]{36})\./.exec(prompt);
  const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'claim_task', arguments: { task_id: task && task[1] } } });
  const q = http.request(conf.url, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json', 'X-Fake-Agent': '1' } }, (res) => { res.resume(); res.on('end', () => { q.destroy(); done(res.statusCode, /refused/.test(headers.Authorization || '')); }); });
  q.on('error', () => done('no network', null));
  q.end(body);
});
