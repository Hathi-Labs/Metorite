// A fake native Claude Code. The test copies it to <temp home>/.local/share/claude/versions/<N.N.N>.
// Its version is its own file name. FAKE_PLAN says what goes wrong. It records each call.
const fs = require('node:fs');
const path = require('node:path');
const plan = JSON.parse(process.env.FAKE_PLAN || '{}');
const me = path.basename(__filename);
const args = process.argv.slice(2);
const versions = path.join(process.env.HOME, '.local', 'share', 'claude', 'versions');
if (path.dirname(__filename) !== versions) throw new Error('This fake runs only in its own temp home.');
const lives = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const before = fs.existsSync(process.env.FAKE_RECORD) ? fs.readFileSync(process.env.FAKE_RECORD, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)) : [];
// `beside` is true when an updater of an earlier call still lives.
fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ me, args, pid: process.pid, beside: before.some((r) => ['update', 'install'].includes((r.args || [])[0]) && r.pid !== process.pid && lives(r.pid)), token: Object.values(process.env).some((v) => v.includes('mbt_')) }) + '\n');
// A fake never outlives its test: each long wait ends by itself.
const stay = (ms) => { const t = setInterval(() => {}, 1000); setTimeout(() => clearInterval(t), ms); };
const put = (v, text) => {
  const at = path.join(versions, v);
  if (!fs.existsSync(at) || text) fs.writeFileSync(at, text || fs.readFileSync(__filename, 'utf8'), { mode: 0o755 });
  const link = path.join(process.env.HOME, 'bin', 'claude');
  fs.rmSync(link, { force: true });
  fs.symlinkSync(at, link);
};
const has = (list) => (list || []).includes(me);
if (args[0] === '--version') { console.log(plan.versionText || `${me} (Claude Code)`); if (has(plan.badVersion)) process.exitCode = 1; }
else if (args[0] === '--help') { console.log('Usage: claude'); if (has(plan.badHelp)) { console.error('help is broken'); process.exitCode = 3; } }
else if (args[0] === 'update') {
  if (plan.next) put(plan.next, plan.brokenNext ? 'not a program' : undefined);
  if (plan.dropOld) fs.rmSync(__filename);
  console.log('Checking for updates');
  console.error(plan.said || 'vendor line');
  if (plan.updateCode) process.exitCode = plan.updateCode;
  // `hold`: the update runs until the test makes the file `go` in its home, so no test depends on a time.
  if (plan.hold) { process.on('SIGTERM', () => {}); const go = path.join(process.env.HOME, 'go'); const end = Date.now() + 150000; const t = setInterval(() => { if (fs.existsSync(go) || Date.now() > end) clearInterval(t); }, 50); }
  if (plan.hang) { process.on('SIGTERM', () => {}); stay(plan.hangMs || 30000); }
} else if (args[0] === 'install') { if (plan.installFails) { console.error('no install'); process.exitCode = 1; }
  // The real 2.1.356 does this: it says success and leaves the launcher where it is.
  else if (args[1] !== me || args.includes('--force')) put(args[1]);
  if (!plan.installFails) console.log(`Claude Code ${args[1]} is installed`);
} else if (args[0] === 'auth') console.log(JSON.stringify({ loggedIn: true }));
else if (args[0] === '-p') { // a job of a watcher
  setTimeout(() => { console.log(JSON.stringify({ type: 'result', is_error: false, result: 'done', session_id: 'sess-native' })); process.exit(0); }, plan.jobMs || 0);
}
