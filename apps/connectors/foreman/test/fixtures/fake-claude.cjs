// A fake `claude`. SYNTHETIC: it follows the stream-json shape we saw in a live call.
// The job text picks the behaviour. It records its argv and prompt to FAKE_RECORD.
const fs = require('fs');
const cp = require('child_process');
const a = process.argv.slice(2);
const val = (f) => { const i = a.indexOf(f); return i >= 0 ? a[i + 1] : null; };
if (a[0] === '--version') { console.log('9.9.9 (Fake Claude)'); process.exit(0); }
if (a[0] === 'auth') { if (process.env.FAKE_AUTH_MS) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(process.env.FAKE_AUTH_MS)); console.log(JSON.stringify({ loggedIn: true, ...(process.env.FAKE_EMAIL === 'none' ? {} : { email: process.env.FAKE_EMAIL || 'secret@example.invalid' }), ...(process.env.FAKE_ORG ? { orgId: process.env.FAKE_ORG } : {}) })); process.exit(0); }
let prompt = '';
process.stdin.on('data', (d) => { prompt += d; });
process.stdin.on('end', run);
const out = (o) => fs.writeSync(1, JSON.stringify(o) + '\n');
function run() {
  if (process.env.FAKE_RECORD) fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ argv: a, prompt, hasMarker: 'CLAUDECODE' in process.env || 'CLAUDE_CODE_ENTRYPOINT' in process.env, cwd: process.cwd() }) + '\n');
  const sid = /BADSESSION/.test(prompt) ? '--evil' : (val('--resume') || val('--session-id') || 'sess-new');
  out({ type: 'system', subtype: 'init', session_id: sid });
  const m = /GRANDCHILD (\S+)/.exec(prompt);
  if (m) {
    const g = cp.spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore' });
    fs.writeFileSync(m[1], JSON.stringify({ child: process.pid, grandchild: g.pid }));
  }
  if (/BIGLINE/.test(prompt)) { const chunk = 'x'.repeat(1 << 20); for (let i = 0; i < 30; i++) fs.writeSync(1, chunk); fs.writeSync(1, '\n'); }
  if (/BIG/.test(prompt) && !/BIGLINE/.test(prompt)) {
    const line = JSON.stringify({ type: 'assistant', message: { content: [{ type: 'text', text: 'y'.repeat(300) }] } }) + '\n';
    for (let i = 0; i < 100000; i++) fs.writeSync(1, line);
  }
  if (/ASK/.test(prompt)) out({ type: 'assistant', message: { content: [{ type: 'tool_use', name: 'AskUserQuestion', input: { questions: [{ question: 'Which folder?' }] } }] } });
  if (/LATE/.test(prompt)) setInterval(() => out({ type: 'assistant', message: { content: [{ type: 'text', text: 'late-output' }] } }), 150);
  if (/HANG/.test(prompt) || m) { setInterval(() => {}, 1000); return; }
  const ms = (/SLEEP (\d+)/.exec(prompt) || [0, 0])[1];
  setTimeout(() => {
    out({ type: 'assistant', message: { content: [{ type: 'text', text: 'reply to: ' + prompt.trim().slice(0, 40) }] } });
    if (/LIMIT/.test(prompt)) out({ type: 'result', is_error: true, result: 'Usage limit reached', session_id: sid });
    else out({ type: 'result', is_error: false, result: 'reply to: ' + prompt.trim().slice(0, 40), session_id: sid });
    process.exit(/FAIL/.test(prompt) ? 3 : 0);
  }, Number(ms));
}
