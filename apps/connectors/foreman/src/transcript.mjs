// @ts-check
/**
 * The transcript of a `claude --bg` session, for the work log (SRV-5c, metorite_forge.md §23.5 H).
 * bgsupervisor.mjs shows it each look at the state of the session. It gives the new lines of the
 * main session to the collector of worklog.mjs, and that one masks them. So there is one mask, one
 * sender and one yes.
 *
 * ⚠️ A person can write in the same session, before and after the turn. So each line needs a proof
 * that it is of this turn. A line with no proof goes away.
 *
 * ⚠️ THE YES. The collector asks if the log is on. This file only sees that the saved yes changed,
 * and then it drops each line that is older than that moment.
 *
 * This file writes nothing, and it uses no network. Fence: test/worklog-bg.test.mjs.
 */
import fs from 'node:fs';
import path from 'node:path';
import { contentOf, isApiError } from './adapters.mjs';
import { claudeHome } from './bg.mjs';
import { isInside, validSessionId } from './safety.mjs';
import { settings, workLogYesFile } from './store.mjs';

/** The new bytes of one look, the bytes of the last read, and the longest line. */
export const READ = Object.freeze({ LOOK: 1024 * 1024, END: 8 * 1024 * 1024, LINE: 256 * 1024 });
/** The last answer and the state file do not get their times in the same moment. */
const AFTER_MS = 1000;
/** A state that ends the turn. */
const OVER = new Set(['done', 'failed', 'stopped']);
/** A link and a pipe that take the place of the file after the check do not open. Windows has neither flag. */
const FLAGS = fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW ?? 0) | (fs.constants.O_NONBLOCK ?? 0);
const NONE = Buffer.alloc(0);

/** The saved yes as plain text. It only shows a change, and worklog.mjs alone reads what it says. */
function yesText() {
  try { return settings().workLog ? fs.readFileSync(workLogYesFile(), 'utf8') : null; } catch { return null; }
}

/**
 * The real path of the transcript of a session, or null: a regular file with the name
 * `<session>.jsonl` in the `projects` folder of Claude Code. Each link is followed first.
 * @param {string|null} file @param {string|null} session
 */
export function transcriptPath(file, session) {
  if (typeof file !== 'string' || !path.isAbsolute(file) || !validSessionId(session)) return null;
  const name = `${session}.jsonl`;
  if (path.basename(file) !== name) return null;
  try {
    const real = fs.realpathSync.native(file);
    const root = fs.realpathSync.native(path.join(claudeHome(), 'projects'));
    return path.basename(real) === name && isInside(root, real) && fs.lstatSync(real).isFile() ? real : null;
  } catch { return null; }
}

/**
 * The transcript of one turn. `since` is the start of the turn, in milliseconds. `take` gets the
 * two keys of the log for each good line.
 * @param {{since:number,take:(ev:{said?:string[],steps?:import('./adapters.mjs').Step[]})=>void,now?:()=>number,yes?:()=>string|null}} o
 */
export function newTranscript({ since, take, now = Date.now, yes = yesText }) {
  /** The first good file. @type {{given:string|null,session:string|null,real:string,ino:number|null}|null} */
  let file = null;
  /** What the state file said last. @type {{transcript:string|null,sessionId:string|null}|null} */
  let seen = null;
  /** True after something that this file cannot follow. Nothing more leaves then. */
  let lost = false;
  let over = false;
  /** True when the agent wrote a line of this turn. */
  let spoke = false;
  /** True while `early` only looks. */
  let peeking = false;
  let at = 0;
  /** An unfinished last line. */
  let part = NONE;
  /** True in the rest of a line that is too long. */
  let dropping = false;
  /** No line after this moment is of the turn. */
  let cut = Infinity;
  let saved = yes();
  /** No line before this moment may leave. */
  let from = since;
  /** True when the transcript held a text of the agent, also when it did not leave. */
  let told = false;
  /** True when the transcript held an error of the API. The answer of the state file can then be that error. */
  let failed = false;
  let answer = '';
  let answerAt = 0;

  /** The moment of the yes that holds now, or the start of the turn. With no yes, nothing may leave: the collector reads the yes again, and it can find a new one. */
  const allowed = () => { const y = yes(); if (y !== saved) { saved = y; from = now(); } return saved === null ? Infinity : from; };

  /** @param {Buffer} raw */
  function onLine(raw) {
    let o;
    try { o = JSON.parse(raw.toString('utf8')); } catch { return; }
    if (!o || (o.type !== 'assistant' && o.type !== 'user') || o.isSidechain !== false || o.sessionId !== file?.session || o.isMeta || o.agentId !== undefined) return;
    if (o.parent_tool_use_id !== undefined && o.parent_tool_use_id !== null) return; // the mark of a sub-agent in the stream of `-p`
    const t = typeof o.timestamp === 'string' ? Date.parse(o.timestamp) : NaN;
    if (!(t >= since)) return;
    if (t <= cut && o.type === 'assistant') spoke = true;
    if (peeking) return;
    if (isApiError(o)) { failed = true; return; } // also after the cut: the state file can have that error already
    if (t > cut) return;
    const ev = contentOf(o);
    if (ev.said?.some((s) => s.trim())) told = true;
    if (t >= allowed() && (ev.said || ev.steps)) take(ev);
  }
  /** Cut the bytes into lines before they become text, so no letter breaks. @param {Buffer} buf */
  function onBytes(buf) {
    let i = 0;
    for (let n; (n = buf.indexOf(10, i)) >= 0; i = n + 1) {
      const line = part.length ? Buffer.concat([part, buf.subarray(i, n)]) : buf.subarray(i, n);
      const good = !dropping && line.length <= READ.LINE;
      part = NONE; dropping = false;
      if (good) { try { onLine(line); } catch { /* this line only */ } }
    }
    if (!dropping) part = Buffer.concat([part, buf.subarray(i)]);
    if (part.length > READ.LINE) { part = NONE; dropping = true; }
  }
  /** Find the file of the turn. The session can name it before it is there. */
  function find() {
    const real = file || !seen ? null : transcriptPath(seen.transcript, seen.sessionId);
    if (real && seen) file = { given: seen.transcript, session: seen.sessionId, real, ino: null };
  }
  /** Read what is new, `max` bytes at most. The last read takes the newest ones. @param {number} max @param {boolean} [last] */
  function read(max, last = false) {
    if (!file) return;
    const real = transcriptPath(file.given, file.session);
    if (!real) return; // the next look tries again
    if (real !== file.real) { lost = true; return; }
    const fd = fs.openSync(real, FLAGS);
    try {
      const s = fs.fstatSync(fd);
      if (!s.isFile() || s.size < at || (file.ino !== null && s.ino !== file.ino)) { lost = true; return; } // shorter, or another file
      file.ino = s.ino;
      if (last && s.size - at > max) { at = s.size - max; part = NONE; dropping = true; } // the last words count more
      const buf = Buffer.alloc(Math.min(max, s.size - at));
      let n = 0;
      for (let got; n < buf.length && (got = fs.readSync(fd, buf, n, buf.length - n, at + n)) > 0;) n += got;
      at += n;
      onBytes(buf.subarray(0, n));
      return at === s.size && !part.length && !dropping;
    } finally { fs.closeSync(fd); }
  }
  /** True when the state said "over" before the agent did anything: a session that only starts can do that for a moment. In doubt it is false, and the cut stays. */
  function early() {
    if (spoke || answer || !file) return false;
    const kept = { at, part, dropping };
    peeking = true;
    try { return read(READ.LOOK) === true && !spoke; } catch { return false; } finally { peeking = false; ({ at, part, dropping } = kept); }
  }

  return {
    /** One look at the state of the session. @param {NonNullable<ReturnType<typeof import('./bg.mjs').bgState>>} st */
    look(st) {
      if (over || lost) return;
      if (file && (st.transcript !== file.given || st.sessionId !== file.session)) { lost = true; return; }
      if (seen?.sessionId && st.sessionId !== seen.sessionId) { lost = true; return; } // the first session is the one of the job
      seen = { transcript: st.transcript, sessionId: st.sessionId };
      find();
      const changed = st.changedAt ?? now();
      if (st.state === 'working' || (cut !== Infinity && early())) cut = Infinity;
      if (OVER.has(st.state)) cut = Math.min(cut, changed + AFTER_MS);
      allowed();
      if (st.answer !== answer && changed <= cut) { answer = st.answer; answerAt = changed; }
      if (cut === Infinity) read(READ.LOOK); // with a cut, the lines wait: the session can go back to work
    },
    /** Foreman ends the turn now. */
    close() { cut = Math.min(cut, now()); },
    /** The last read. `answered` is true when the turn ended well: with no text in the transcript, the log then holds the final answer. @param {boolean} answered */
    end(answered) {
      if (over) return;
      over = true;
      cut = Math.min(cut, now());
      if (!lost) {
        try { find(); read(READ.END, true); } catch { /* the answer can still go */ }
        if (part.length && !lost) { try { onLine(part); } catch { /* an unfinished line */ } }
      }
      if (answered && !lost && !told && !failed && answer.trim() && !/^\s*API Error:/.test(answer) && answerAt >= allowed()) take({ said: [answer] });
    },
  };
}
