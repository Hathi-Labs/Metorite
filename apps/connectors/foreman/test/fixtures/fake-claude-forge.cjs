// A fake `claude` for a job of the sync loop (FORGE-7). SYNTHETIC.
// It records its arguments, its environment and its prompt to FAKE_RECORD, so a
// test can look for a token there. It writes its pid, and the pid of a
// grandchild, to FAKE_PIDS/<pid>.json. FAKE_FORGE_MODE picks the behaviour:
//   quick    : it ends at once with a result
//   limit    : it ends at a limit, with the reset time of FAKE_RESET (a JSON value)
//   stubborn : it and its grandchild ignore SIGTERM, and they run on
//   polite   : it ends at SIGTERM, and its grandchild ignores SIGTERM
//   stream   : it writes the files 1.jsonl, 2.jsonl, ... of the folder FAKE_STREAM when each one is there, and it ends
//              when the file `end` is there. A resumed session writes tell.jsonl and ends.
//   (none)   : it runs on, and SIGTERM ends it
const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const a = process.argv.slice(2);
if (a[0] === '--version') { console.log('9.9.9 (Fake Claude)'); process.exit(0); }
if (a[0] === 'auth') { console.log(JSON.stringify({ loggedIn: true, email: 'secret@example.invalid' })); process.exit(0); }
const mode = process.env.FAKE_FORGE_MODE || '';
const out = (o) => fs.writeSync(1, JSON.stringify(o) + '\n');
if (mode === 'stubborn') process.on('SIGTERM', () => {});
if (mode === 'polite') process.on('SIGTERM', () => process.exit(0));
let prompt = '';
process.stdin.on('data', (d) => { prompt += d; });
process.stdin.on('end', () => {
  if (process.env.FAKE_RECORD) fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ argv: a, env: process.env, prompt, cwd: process.cwd() }) + '\n');
  out({ type: 'system', subtype: 'init', session_id: 'sess-forge' });
  if (mode === 'quick') { out({ type: 'result', is_error: false, result: 'done', session_id: 'sess-forge' }); process.exit(0); }
  if (mode === 'limit') {
    out({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', ...(process.env.FAKE_RESET ? { resetsAt: JSON.parse(process.env.FAKE_RESET) } : {}) } });
    out({ type: 'result', is_error: true, result: 'Usage limit reached', session_id: 'sess-forge' });
    process.exit(1);
  }
  if (mode === 'stream') {
    const at = (n) => path.join(process.env.FAKE_STREAM, n);
    const write = (n) => { const buf = fs.readFileSync(at(n)); for (let i = 0; i < buf.length;) i += fs.writeSync(1, buf, i); };
    if (a.includes('--resume')) { write('tell.jsonl'); process.exit(0); }
    let n = 1;
    setInterval(() => {
      while (fs.existsSync(at(`${n}.jsonl`))) write(`${n++}.jsonl`);
      if (fs.existsSync(at('end'))) process.exit(0);
    }, 50);
    return;
  }
  let grandchild = null;
  if (mode === 'stubborn' || mode === 'polite') {
    grandchild = cp.spawn(process.execPath, ['-e', "process.on('SIGTERM',()=>{});setInterval(()=>{},1000)"], { stdio: 'ignore' }).pid;
  }
  if (process.env.FAKE_PIDS) {
    // A test reads this folder while the job starts. A rename puts the whole
    // file there at once, so no reader sees it empty.
    const part = `${process.env.FAKE_PIDS}.${process.pid}.part`;
    fs.writeFileSync(part, JSON.stringify({ child: process.pid, grandchild }));
    fs.renameSync(part, path.join(process.env.FAKE_PIDS, `${process.pid}.json`));
  }
  setInterval(() => {}, 1000);
});
