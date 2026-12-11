// @ts-check
/**
 * One copy of the project for each task: a git worktree beside the project, on
 * its own branch. So a job never touches the work of a person, and an answer
 * goes on from the earlier work. Foreman never deletes a copy.
 *
 * The name of the copy and of the branch come from the id of the task only.
 * Git runs with no shell, and it runs no hook of the project. It runs in the
 * project itself and never in a copy, where an agent can change files.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { findProgram, launchable } from './resolve.mjs';
import { isInside, overlaps, withoutTokens } from './safety.mjs';
import { clearOfForeman, copies, homeDir, saveCopy, settings, testOn } from './store.mjs';

const WIN = process.platform === 'win32';
const fetchMs = () => (testOn() && Number(process.env.FOREMAN_FETCH_MS)) || 30000;
const ADD_MS = 600000;

/** True when a folder is the top of a git project. */
export const isProject = (folder) => fs.existsSync(path.join(folder, '.git'));

/** End a git of ours and everything below it. @param {import('node:child_process').ChildProcess} child */
function endTree(child) {
  try {
    if (WIN) spawnSync(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'taskkill.exe'), ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, shell: false, timeout: 5000, stdio: 'ignore' });
    else if (child.pid) process.kill(-child.pid, 'SIGKILL');
  } catch { /* gone */ }
}

/**
 * Run git. It never asks a question. Returns the exit code, the output and the last line of its errors.
 * The time limit is our own timer: a child of git can hold the pipes open for long after git ended.
 * @param {string} repo @param {string[]} args @param {number} [ms]
 * @returns {Promise<{code:number,out:string,err:string,late?:boolean}>}
 */
function git(repo, args, ms = 30000) {
  const program = findProgram('git');
  if (!program) throw new Error('Git is not installed, so Foreman cannot make a copy of the project. Install git, then try again.');
  const { command, prefix } = launchable(program);
  const env = Object.fromEntries(Object.entries(withoutTokens(process.env)).filter(([k]) => !/^GIT_/i.test(k)));
  Object.assign(env, { GIT_TERMINAL_PROMPT: '0', GCM_INTERACTIVE: 'never', LC_ALL: 'C' });
  const safe = ['-C', repo, '-c', `core.hooksPath=${path.join(homeDir(), 'no-hooks')}`, '-c', 'core.fsmonitor=false', '-c', 'protocol.ext.allow=never', '-c', 'http.lowSpeedLimit=1000', '-c', 'http.lowSpeedTime=20', ...(WIN ? ['-c', 'core.longpaths=true'] : [])];
  return new Promise((resolve) => {
    let out = '';
    let err = '';
    const child = spawn(command, [...prefix, ...safe, ...args], { env, shell: false, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'], cwd: repo, detached: !WIN });
    const end = (r) => { clearTimeout(timer); resolve(r); };
    const timer = setTimeout(() => {
      endTree(child);
      child.stdout.destroy(); child.stderr.destroy(); child.unref();
      resolve({ code: -1, out, err: 'git took too long', late: true });
    }, ms);
    child.stdout.on('data', (d) => { if (out.length < 1048576) out += d; });
    child.stderr.on('data', (d) => { err = (err + d).slice(-4000); });
    child.on('error', () => end({ code: -1, out, err: 'git did not start' }));
    child.on('close', (code) => end({ code: code ?? -1, out, err: err.trim().split(/[\r\n]+/).pop() || '' }));
  });
}

const lstat = (p) => { try { return fs.lstatSync(p); } catch { return null; } };
const same = (a, b) => (WIN ? a.toLowerCase() === b.toLowerCase() : a === b);

/** The folder where the copies of a project go. @param {string} repo a real path */
function copiesFolder(repo) {
  const name = path.basename(repo);
  const parent = settings().agentsFolder || path.dirname(repo);
  if (!name || isInside(repo, parent)) throw new Error(`The copies of "${repo}" need a folder outside it. Run: foreman config agentsFolder <folder>`);
  return path.join(parent, `${name}-agents`);
}

/** The copies of this machine that are there. @returns {string[]} */
export const copiesHere = () => Object.entries(copies()).filter(([folder, c]) => c && c.ready && lstat(folder)).map(([folder]) => folder);

/** A real folder in its own place: no link and no junction stands in for it. @param {string} folder */
function realOrRefuse(folder) {
  const s = lstat(folder);
  if (!s) return false;
  if (s.isSymbolicLink() || !s.isDirectory() || !same(fs.realpathSync.native(folder), folder)) {
    throw new Error(`"${folder}" is a link or a file, and Foreman needs a folder there. Move it away.`);
  }
  return true;
}

/** The commit that a new copy starts at: the main branch of `origin`, else where the project is now. @param {string} repo */
async function startPoint(repo) {
  const head = (await git(repo, ['symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD'])).out.trim();
  for (const ref of [head, 'refs/remotes/origin/main', 'refs/remotes/origin/master']) {
    if (/^refs\/remotes\/origin\/[\w./-]+$/.test(ref) && (await git(repo, ['rev-parse', '--verify', '--quiet', `${ref}^{commit}`])).code === 0) return ref;
  }
  return 'HEAD';
}

/**
 * The copy of a project for one task. It makes the copy, or it finds the one
 * that an earlier job of the same task left.
 * @param {string} repo the real path of an allowed project @param {string} taskId a UUID @param {(text:string)=>void} [say]
 * @returns {Promise<{folder:string,branch:string}>}
 */
export async function copyFor(repo, taskId, say = () => {}) {
  const m = /^([0-9a-f]{8})-[0-9a-f-]{27}$/.exec(taskId);
  if (!m) throw new Error('The task id is not valid.');
  const branch = `agent/${m[1]}`;
  const top = (await git(repo, ['rev-parse', '--show-toplevel'])).out.trim();
  if (!top || !same(fs.realpathSync.native(top), repo)) throw new Error(`Git cannot read the project "${repo}". Run git status there to see why.`);

  const base = copiesFolder(repo);
  if (!lstat(base)) fs.mkdirSync(base, { recursive: true });
  realOrRefuse(base);
  clearOfForeman(base);
  const folder = path.join(base, m[1]);
  const record = copies()[folder];
  if (realOrRefuse(folder)) {
    if (!record || record.task !== taskId || record.repo !== repo) throw new Error(`Foreman did not make the folder "${folder}" for this task. Move it away.`);
    const listed = (await git(repo, ['worktree', 'list', '--porcelain'])).out.split(/\r?\n/).some((l) => l.startsWith('worktree ') && same(path.normalize(l.slice(9)), folder));
    if (!record.ready || !listed) throw new Error(`The copy of the project in "${folder}" is not complete. Move it away, and run "git worktree prune" in "${repo}".`);
    return { folder, branch };
  }

  const news = await git(repo, ['fetch', '--quiet', 'origin'], fetchMs());
  if (news.late) say('Git got no answer from the origin of the project in time. The copy starts at what is here.'); // also with no network
  const known = (await git(repo, ['show-ref', '--verify', '--quiet', `refs/heads/${branch}`])).code === 0;
  // With --no-track, a plain push can never go to the main branch.
  const add = known ? ['worktree', 'add', folder, branch] : ['worktree', 'add', '--no-track', '-b', branch, folder, await startPoint(repo)];
  saveCopy(folder, { repo, task: taskId, branch, ready: false });
  const r = await git(repo, add, ADD_MS);
  if (r.code !== 0) {
    if (!lstat(folder)) saveCopy(folder, null);
    throw new Error(`Git could not make a copy of the project in "${folder}". ${r.err.slice(0, 200)}`);
  }
  realOrRefuse(folder);
  saveCopy(folder, { repo, task: taskId, branch, ready: true });
  return { folder, branch };
}

/** True when a live job works in this folder or below it. @param {{folder:string|null}[]} jobs @param {string} folder */
export const worksIn = (jobs, folder) => jobs.some((j) => j.folder && isInside(folder, j.folder));
/** The same, or above it: for a plain folder, which has no copies. @param {{folder:string|null}[]} jobs @param {string} folder */
export const busy = (jobs, folder) => jobs.some((j) => j.folder && overlaps(folder, j.folder));
