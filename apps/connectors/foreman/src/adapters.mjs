// @ts-check
/**
 * The adapter table. ONE declarative entry per coding CLI.
 *
 * An entry says: which programs to look for, how to ask the version, how to
 * start one job with no screen, how to resume a session, and how to read an
 * output line into an event.
 *
 * Template items are a string or `{ if: 'model'|'session'|'mcp'|'edits'|'commands', args: [...] }`.
 * A placeholder (`{job}` `{folder}` `{model}` `{session}` `{mcp}`) is always a whole
 * argument. The job text never passes through a shell.
 *
 * `proof` says what we confirmed, for each of start, resume and parse:
 *   live      we ran it on this PC.
 *   docs      the vendor page in `source` states it. We did not run it.
 *   help      the installed `--help` lists the flag. We did not run it.
 *   untested  we could not confirm it. Treat it as a guess.
 *
 * `said` and `steps` are for the work log (metorite_forge.md §23.5). They come from a line of the main session
 * only, and worklog.mjs gets these two keys and no other one.
 *
 * @typedef {{id:string,k:string,file?:string}|{id:string,failed:boolean}} Step the start of a tool, or its end
 * @typedef {{text?:string,chunk?:boolean,sessionId?:string,mode?:string,done?:boolean,error?:string,limit?:string,limitReset?:number,question?:string,said?:string[],steps?:Step[]}} Event
 * @typedef {string|{if?:string,args:string[]}} Item
 * @typedef {{args:Item[],stdin:boolean}} Launch
 * @typedef {{id:string,label:string,programs:string[],versionArgs:string[],
 *   status:null|{args:string[],loggedIn:(out:string,code:number)=>boolean|null},
 *   start:Launch|null,resume:Launch|null,bg?:Launch,newSessionId:boolean,
 *   parse:(line:string)=>Event|null,
 *   proof:{start:string,resume:string,parse:string},
 *   source:{url:string,date:string},notes:string,custom?:boolean,allowUnsafe?:boolean,mcp?:boolean,
 *   commandsMode?:string,account?:{folder:(env?:NodeJS.ProcessEnv)=>string,id:(out:string)=>string|null}}} Adapter
 */
import path from 'node:path';
import { claudeHome } from './bg.mjs';
import { homeDir, readJson } from './store.mjs';
import { findUnsafeArg, validSessionId } from './safety.mjs';

const LIMIT = /(usage|rate|quota|credit)[ _-]?limit|limit reached|too many requests|\b429\b/i;

/** @param {string} line @returns {any} */
function json(line) {
  const t = line.trim();
  if (!t.startsWith('{')) return undefined;
  try { return JSON.parse(t); } catch { return undefined; }
}

/** @param {string} msg @param {Event} ev @returns {Event} */
function fail(msg, ev = {}) {
  const e = { ...ev, error: msg };
  if (LIMIT.test(msg)) e.limit = msg.slice(0, 300);
  return e;
}

/**
 * The reset time that a CLI names, in milliseconds, or undefined for a value that is no
 * time. Claude Code gives Unix seconds. `limits.mjs` holds the bounds, because they
 * need the time of the job. @param {unknown} v
 */
function resetTime(v) {
  const ms = typeof v === 'string' ? Date.parse(v) : typeof v === 'number' ? (v < 1e11 ? v * 1000 : v) : NaN;
  return ms > 0 && ms < 8.64e15 ? Math.round(ms) : undefined;
}

/** The kind of each tool (§23.5 B). A tool that is not here is `other`. */
const TOOL_KINDS = new Map(Object.entries({
  Read: 'read', Edit: 'change', Write: 'change', NotebookEdit: 'change', Grep: 'search', Glob: 'search', ToolSearch: 'search',
  PowerShell: 'command', WebFetch: 'web', WebSearch: 'web', Agent: 'agent', Task: 'agent',
}));
const TESTS = /^(?:(?:uv run|npx|python -m) +){0,3}(?:pytest|vitest|jest|playwright test|node --test|npm test|npm run test|pnpm test|yarn test|go test|cargo test|dotnet test)(?![^\s;&|])/;

/**
 * The kind of one step. The command and the file stay in this process: the command only picks
 * the kind, and the file only tells two files apart.
 * @param {unknown} name @param {any} input
 */
function stepOf(name, input) {
  if (typeof name !== 'string') return { k: 'other' };
  if (name.startsWith('mcp__metorite__')) return { k: 'metorite' };
  if (name === 'Bash') {
    const start = typeof input?.command === 'string' ? input.command.trimStart().slice(0, 200).replace(/[ \t]+/g, ' ') : '';
    return { k: TESTS.test(start) ? 'test' : /^(?:git|gh)(?![^\s;&|])/.test(start) ? 'git' : 'command' };
  }
  const k = TOOL_KINDS.get(name) ?? 'other';
  const file = k === 'read' || k === 'change' ? input?.file_path ?? input?.notebook_path : undefined;
  return { k, ...(typeof file === 'string' ? { file } : {}) };
}

/**
 * True for an error of the API that Claude Code wraps in a line of the main session. That text is
 * not of the agent, and it can name an organization, so it is no `said`. @param {any} o
 */
export const isApiError = (o) => Boolean(o.error || o.is_api_error_message || o.isApiErrorMessage || o.message?.model === '<synthetic>');

/**
 * The two keys of the work log, from the content blocks of one line of the main session. The stream
 * of `claude -p` and the transcript of `claude --bg` (transcript.mjs) both use it. Each of them
 * first proves that the line is of the main session, because the marks for that are not the same.
 * A result counts as failed only when `is_error` is true. Its other words are never read.
 * @param {any} o @returns {{said?:string[],steps?:Step[]}}
 */
export function contentOf(o) {
  if (!Array.isArray(o.message?.content)) return {};
  const wrapped = isApiError(o);
  const said = [];
  /** @type {Step[]} */
  const steps = [];
  for (const b of o.message.content) {
    if (o.type === 'assistant' && b?.type === 'text' && typeof b.text === 'string' && !wrapped) said.push(b.text);
    if (o.type === 'assistant' && b?.type === 'tool_use' && typeof b.id === 'string') steps.push({ id: b.id, ...stepOf(b.name, b.input) });
    if (o.type === 'user' && b?.type === 'tool_result' && typeof b.tool_use_id === 'string') steps.push({ id: b.tool_use_id, failed: b.is_error === true });
  }
  return { ...(said.length ? { said } : {}), ...(steps.length ? { steps } : {}) };
}

/**
 * The work log of a line of `claude -p`. Claude Code marks a line of its main session: the key
 * `parent_tool_use_id` is there and it is null. A line of a sub-agent holds an id, and each other
 * line has no such key (test/fixtures/claude-stream-p.jsonl, recorded from 2.1.358).
 * @param {any} o
 */
const logOf = (o) => (o.parent_tool_use_id === null ? contentOf(o) : {});

/** Claude Code stream-json. Confirmed by a live call on this PC. */
function parseClaude(line) {
  const o = json(line);
  if (!o) return line.trim() ? { text: line } : null;
  if (o.type === 'system' && o.session_id && o.subtype === 'init') return { sessionId: o.session_id, ...(typeof o.permissionMode === 'string' ? { mode: o.permissionMode } : {}) };
  // `allowed` and `allowed_warning` both let the work go on, and so do paid credits (`isUsingOverage`). None is a limit.
  if (o.type === 'rate_limit_event' && o.rate_limit_info && o.rate_limit_info.status && !String(o.rate_limit_info.status).startsWith('allowed') && o.rate_limit_info.isUsingOverage !== true) {
    const reset = resetTime(o.rate_limit_info.resetsAt);
    return { limit: `Claude rate limit: ${o.rate_limit_info.status}`, ...(reset ? { limitReset: reset } : {}) };
  }
  if (o.type === 'assistant' && o.message && Array.isArray(o.message.content)) {
    const out = {};
    const texts = [];
    for (const b of o.message.content) {
      if (b.type === 'text' && b.text) texts.push(b.text);
      if (b.type === 'tool_use' && b.name === 'AskUserQuestion') {
        const q = b.input && Array.isArray(b.input.questions) && b.input.questions[0];
        out.question = String((q && q.question) || 'The agent asked a question.').slice(0, 500);
      }
    }
    if (texts.length) out.text = texts.join('\n');
    Object.assign(out, logOf(o));
    return Object.keys(out).length ? out : null;
  }
  if (o.type === 'user') {
    const out = logOf(o);
    return out.steps ? out : null;
  }
  if (o.type === 'result') {
    const ev = { done: true, sessionId: o.session_id, text: typeof o.result === 'string' ? o.result : undefined };
    if (o.is_error) return fail(String(o.result || o.subtype || 'The agent reported an error.'), ev);
    return ev;
  }
  return null;
}

/**
 * The account in the answer of `claude auth status`, or null when it names no address: the
 * address, with the organization when it is there. It is plain text, so only `login.mjs`
 * takes it, and that file makes a keyed digest of it. Metorite gets `accountId`, never this.
 * @param {string} out
 */
function claudeAccountId(out) {
  try {
    const o = JSON.parse(out);
    const name = o && o.loggedIn === true && [o.email, o.account].find((v) => typeof v === 'string' && v.includes('@'));
    return name ? JSON.stringify([name.trim().toLowerCase(), typeof o.orgId === 'string' ? o.orgId : null]) : null;
  } catch { return null; }
}

/** Codex `exec --json` events. Shapes from the vendor page. */
function parseCodex(line) {
  const o = json(line);
  if (!o) return line.trim() ? { text: line } : null;
  if (o.type === 'thread.started') return { sessionId: o.thread_id };
  if (o.type === 'item.completed' && o.item && o.item.type === 'agent_message') return { text: String(o.item.text || '') };
  if (o.type === 'turn.completed') return { done: true };
  if (o.type === 'turn.failed') return fail(String((o.error && o.error.message) || 'The turn failed.'), { done: true });
  if (o.type === 'error') return fail(String(o.message || 'The agent reported an error.'));
  return null;
}

/** Gemini `--output-format stream-json`. Event names from the vendor page. */
function parseGemini(line) {
  const o = json(line);
  if (!o) return line.trim() ? { text: line } : null;
  if (o.type === 'init') return { sessionId: o.session_id || o.sessionId };
  if (o.type === 'message' && o.role !== 'user') {
    const t = typeof o.content === 'string' ? o.content : '';
    return t ? { text: t, chunk: o.delta !== false } : null;
  }
  if (o.type === 'error') return fail(String(o.message || 'The agent reported an error.'));
  if (o.type === 'result') {
    return o.status && o.status !== 'success' ? fail(String((o.error && o.error.message) || o.status), { done: true }) : { done: true };
  }
  return null;
}

/** Antigravity `agy --output-format stream-json`. Envelope fields from the vendor page. */
function parseAntigravity(line) {
  const o = json(line);
  if (!o) return line.trim() ? { text: line } : null;
  const r = o.result && typeof o.result === 'object' ? o.result : o.type === 'result' ? o : null;
  if (r) {
    const ev = { done: true, sessionId: r.conversation_id, text: typeof r.response === 'string' ? r.response : undefined };
    if (r.error) return fail(String(r.error), ev);
    return ev;
  }
  const s = o.step_update;
  if (s && typeof s === 'object') {
    const t = s.text || s.delta || s.content;
    return typeof t === 'string' && t ? { text: t, chunk: true } : null;
  }
  return null;
}

/** A tolerant reader for CLIs whose line shape we could not confirm. */
function parseGuess(line) {
  const o = json(line);
  if (!o) return line.trim() ? { text: line } : null;
  const ev = {};
  const sid = o.sessionId || o.session_id || o.sessionID || (o.session && o.session.id);
  if (typeof sid === 'string') ev.sessionId = sid;
  const t = o.text || o.response || (typeof o.content === 'string' && o.content) || (o.message && typeof o.message.content === 'string' && o.message.content);
  if (typeof t === 'string' && t) ev.text = t;
  if (o.error) return fail(typeof o.error === 'string' ? o.error : String(o.error.message || 'The agent reported an error.'), ev);
  return Object.keys(ev).length ? ev : null;
}

/** Plain text, one line is one text event. Used by a custom CLI. */
const parsePlain = (line) => (line.trim() ? { text: line } : null);

const model = (...flag) => ({ if: 'model', args: [...flag, '{model}'] });

/**
 * A job of `foreman watch` reaches Metorite as this machine. `{mcp}` is a file
 * that names a header command and holds no token. `--strict-mcp-config` drops
 * every other MCP server, so no other sign-in of the person can take its place.
 * An entry that can do this sets `mcp: true`, and only Claude Code can today.
 */
const claudeMcp = { if: 'mcp', args: ['--mcp-config', '{mcp}', '--strict-mcp-config', '--allowedTools', 'mcp__metorite__*'] };

/**
 * What Claude Code may do without a person to ask. A folder that a person allowed
 * with `--commands` gives `auto`: Claude Code checks each command before it runs
 * it. Any other folder gives `acceptEdits`, with no shell at all: the settings of
 * a project can allow commands, and a refused tool wins over them. Foreman never
 * passes a mode that skips the checks.
 */
const CLAUDE_SHELLS = ['Bash', 'PowerShell', 'Monitor'];
const claudeModes = [
  { if: 'commands', args: ['--permission-mode', 'auto'] },
  { if: 'edits', args: ['--permission-mode', 'acceptEdits', '--disallowedTools', ...CLAUDE_SHELLS] },
];

const claudeName = { if: 'name', args: ['{rc}', '-n', '{name}'] };

/** @type {Adapter[]} */
export const ADAPTERS = [
  {
    id: 'claude', label: 'Claude Code', programs: ['claude'], versionArgs: ['--version'],
    status: { args: ['auth', 'status'], loggedIn: (out) => { try { return JSON.parse(out).loggedIn === true; } catch { return null; } } },
    start: { stdin: true, args: ['-p', ...claudeModes, '--output-format', 'stream-json', '--verbose', { if: 'session', args: ['--session-id', '{session}'] }, claudeMcp, model('--model')] },
    resume: { stdin: true, args: ['-p', ...claudeModes, '--output-format', 'stream-json', '--verbose', '--resume', '{session}', claudeMcp, model('--model')] },
    newSessionId: true, parse: parseClaude, mcp: true, commandsMode: 'auto',
    // What identifies the account: the folder of its settings, and a digest from the status command (login.mjs).
    account: { folder: claudeHome, id: claudeAccountId },
    // FORGE-STEER: the start of a session that a person can open. `-p` has no Remote Control.
    // `{rc}` is one whole argument, `--remote-control=<name>`, and it comes before each list flag.
    bg: { stdin: true, args: ['--bg', claudeName, ...claudeModes, claudeMcp, model('--model')] },
    proof: { start: 'live', resume: 'docs', parse: 'live' },
    source: { url: 'https://code.claude.com/docs/en/headless', date: '2026-12-10' },
    notes: 'acceptEdits lets it edit files and refuses other asks. auto lets it run the commands that Claude Code judges safe. The line shapes were seen in one live call. The --session-id flag is in `claude --help` (2.1.333), and it is not on the cited page.',
  },
  {
    id: 'codex', label: 'OpenAI Codex CLI', programs: ['codex'], versionArgs: ['--version'],
    status: { args: ['login', 'status'], loggedIn: (_o, code) => code === 0 },
    start: { stdin: true, args: ['exec', '--json', '--sandbox', 'workspace-write', '-C', '{folder}', model('-m'), '-'] },
    resume: { stdin: false, args: ['exec', '--json', '--sandbox', 'workspace-write', '-C', '{folder}', model('-m'), 'resume', '{session}', '{job}'] },
    newSessionId: false, parse: parseCodex,
    proof: { start: 'docs', resume: 'untested', parse: 'docs' },
    source: { url: 'https://developers.openai.com/codex/noninteractive', date: '2026-12-10' },
    notes: 'Not run here. The page puts -C and --sandbox before resume. The page does not show --json after resume.',
  },
  {
    id: 'gemini', label: 'Gemini CLI', programs: ['gemini'], versionArgs: ['--version'], status: null,
    start: { stdin: false, args: ['--output-format', 'stream-json', '--approval-mode', 'auto_edit', model('-m'), '-p', '{job}'] },
    resume: { stdin: false, args: ['--output-format', 'stream-json', '--approval-mode', 'auto_edit', '-r', '{session}', model('-m'), '-p', '{job}'] },
    newSessionId: false, parse: parseGemini,
    proof: { start: 'docs', resume: 'docs', parse: 'untested' },
    source: { url: 'https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/cli-reference.md', date: '2026-12-10' },
    notes: 'The flags are on the cited CLI reference. The event names are on https://geminicli.com/docs/cli/headless/, which does not show the flags or the event fields, so the field names are a guess.',
  },
  {
    id: 'antigravity', label: 'Google Antigravity CLI', programs: ['agy', 'antigravity'], versionArgs: ['--version'], status: null,
    start: { stdin: false, args: ['-p', '{job}', '--output-format', 'stream-json', model('--model')] },
    resume: { stdin: false, args: ['-p', '{job}', '--output-format', 'stream-json', '--conversation', '{session}', model('--model')] },
    newSessionId: false, parse: parseAntigravity,
    proof: { start: 'docs', resume: 'docs', parse: 'untested' },
    source: { url: 'https://antigravity.google/docs/cli/headless/', date: '2026-12-10' },
    notes: 'Not run here. The step_update text field is a guess. In headless mode the default asks for review, so some jobs may stop at a question.',
  },
  {
    id: 'copilot', label: 'GitHub Copilot CLI', programs: ['copilot'], versionArgs: ['--version'], status: null,
    start: { stdin: false, args: ['-p', '{job}', '--output-format', 'json', '--no-ask-user', '--allow-tool', 'write', { if: 'session', args: ['--session-id', '{session}'] }, model('--model')] },
    resume: { stdin: false, args: ['-p', '{job}', '--output-format', 'json', '--no-ask-user', '--allow-tool', 'write', '--session-id', '{session}', model('--model')] },
    newSessionId: true, parse: parseGuess,
    proof: { start: 'untested', resume: 'untested', parse: 'untested' },
    source: { url: 'copilot --help (version 1.0.79, read on this PC)', date: '2026-12-10' },
    notes: 'Every flag is in the installed help. We did not run it, so no live call was spent. The help says --allow-all-tools is needed for non-interactive mode, and Foreman never passes it. A job may therefore be refused tools it needs.',
  },
  {
    id: 'opencode', label: 'OpenCode', programs: ['opencode'], versionArgs: ['--version'], status: null,
    start: { stdin: false, args: ['run', '--format', 'json', model('--model'), '{job}'] },
    resume: { stdin: false, args: ['run', '--format', 'json', '--session', '{session}', model('--model'), '{job}'] },
    newSessionId: false, parse: parseGuess,
    proof: { start: 'untested', resume: 'untested', parse: 'untested' },
    source: { url: 'https://opencode.ai/docs/cli/', date: '2026-12-10' },
    notes: 'The page confirms only `opencode run "prompt"`. Every other flag is a guess.',
  },
];

/**
 * Load the custom entries of agents.json. A bad entry is skipped and named.
 * @returns {{adapters:Adapter[],problems:string[]}}
 */
export function loadCustom() {
  const raw = readJson(path.join(homeDir(), 'agents.json'), null);
  const table = raw && typeof raw === 'object' ? (raw.agents && typeof raw.agents === 'object' ? raw.agents : raw) : {};
  const adapters = [];
  const problems = [];
  for (const [id, e] of Object.entries(table)) {
    if (!/^[a-z][a-z0-9_-]{0,30}$/.test(id)) { problems.push(`Custom agent "${id}" has a bad id. Use lower-case letters, digits, - and _.`); continue; }
    if (!e || typeof e.program !== 'string' || !Array.isArray(e.args)) { problems.push(`Custom agent "${id}" needs "program" and "args" in agents.json.`); continue; }
    const unsafe = findUnsafeArg(e.args);
    if (unsafe && e.allowUnsafe !== true) { problems.push(`Custom agent "${id}" uses "${unsafe}", which skips permission checks. Remove it, or set "allowUnsafe": true on that entry.`); continue; }
    const launch = { stdin: e.stdin === true, args: e.args };
    const resume = Array.isArray(e.resume) ? { stdin: e.stdin === true, args: e.resume } : null;
    adapters.push({
      id, label: String(e.label || id), programs: [e.program], versionArgs: Array.isArray(e.versionArgs) ? e.versionArgs : ['--version'],
      status: null, start: launch, resume, newSessionId: false, parse: parsePlain,
      proof: { start: 'untested', resume: 'untested', parse: 'untested' },
      source: { url: 'agents.json', date: '' }, notes: 'A custom entry. Each output line is one line of text.', custom: true, allowUnsafe: e.allowUnsafe === true,
    });
  }
  return { adapters, problems };
}

/** @returns {{adapters:Adapter[],problems:string[]}} built-in entries first */
export function allAdapters() {
  const c = loadCustom();
  const builtIn = new Set(ADAPTERS.map((a) => a.id));
  const extra = c.adapters.filter((a) => !builtIn.has(a.id));
  const problems = [...c.problems, ...c.adapters.filter((a) => builtIn.has(a.id)).map((a) => `Custom agent "${a.id}" has the id of a built-in agent. Choose another id.`)];
  return { adapters: [...ADAPTERS, ...extra], problems };
}

/**
 * Can this CLI take a task of Metorite (metorite_forge.md §21.3)? It starts with no person
 * at the screen, and it signs in to Metorite as this machine. The report and the check of an
 * order ask this one function. @param {Adapter|null|undefined} a @returns {boolean}
 */
export const takesTasks = (a) => Boolean(a && a.start && a.mcp === true);

/** @param {string} id @returns {Adapter} */
export function getAdapter(id) {
  const a = allAdapters().adapters.find((x) => x.id === id);
  if (!a) throw new Error(`There is no agent "${id}". Run: foreman agents`);
  return a;
}

/**
 * Fill a template. Each placeholder is a whole argument.
 * An item with `if` is dropped when its value is missing.
 * @param {Item[]} template
 * @param {{job?:string,folder?:string,model?:string,session?:string,mcp?:string,name?:string,edits?:boolean,commands?:boolean}} v
 * @returns {string[]}
 */
export function expand(template, v) {
  if (v.session !== undefined && !validSessionId(v.session)) throw new Error('The session id is not a valid session id. Start a new job instead.');
  const out = [];
  const put = (s) => {
    const m = /^\{(job|folder|model|session|mcp|name|rc)\}$/.exec(s);
    // The job text always starts with a fixed line, so no CLI reads it as an option.
    out.push(m ? (m[1] === 'job' ? `Task:\n${v.job}` : m[1] === 'rc' ? `--remote-control=${v.name}` : String(v[m[1]])) : s);
  };
  for (const item of template) {
    if (typeof item === 'string') {
      if (item === '{model}' && !v.model) continue;
      if (item === '{session}' && !v.session) continue;
      put(item);
    } else if (!item.if || v[item.if]) item.args.forEach(put);
  }
  return out;
}

/** Fence helper: the start and resume argv of every built-in, with sample values. */
export function sampleArgv(a) {
  const v = { job: 'job', folder: 'folder', model: 'm', session: 's', mcp: 'mcp.json', edits: true, commands: true };
  return [a.start, a.resume, a.bg].filter(Boolean).map((l) => expand(l.args, v));
}

