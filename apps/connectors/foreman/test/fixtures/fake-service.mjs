// A made-up service manager for test/selfupdate-swap.test.mjs. It runs `node <main> watch`, and again after each end,
// until the unit file is gone. It ends only its own child. It is also the launcher of Windows: the parent of the watcher.
import fs from 'node:fs';
import { spawn } from 'node:child_process';
const [main, unit, pidFile] = process.argv.slice(2);
let child = null; let over = false;
const run = () => {
  if (over || !fs.existsSync(unit)) return;
  child = spawn(process.execPath, [main, 'watch'], { stdio: 'ignore', windowsHide: true, env: { ...process.env, FOREMAN_SERVICE: unit } });
  fs.writeFileSync(pidFile, String(child.pid));
  child.on('exit', () => { child = null; fs.writeFileSync(pidFile, '0'); setTimeout(run, 250); });
};
process.stdin.on('end', () => { over = true; if (!child) process.exit(0); child.on('exit', () => process.exit(0)); child.kill('SIGKILL'); }).resume();
run();
setInterval(() => {}, 1000);
