// The work log of a `claude --bg` job (SRV-5c, §23.5 H): the transcript, the cut and the final answer.
// SYNTHETIC, and no live call. test/fixtures/claude-transcript-bg.jsonl is built BY HAND, from the keys,
// the types and the order of one real transcript. Each text in it is made up, and LEAK marks what may not leave.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { ME, MACHINE, newToken, PERSON, world } from './forge-helpers.mjs';
import { installFake, sleep, until, WIN } from './helpers.mjs';
import { getAdapter } from '../src/adapters.mjs';
import { bgState } from '../src/bg.mjs';
import { runnerStamp, saveConnection, saveRunner } from '../src/connection.mjs';
import { jobDir, workLogYesFile } from '../src/store.mjs';
import { newTranscript, READ, transcriptPath } from '../src/transcript.mjs';
import { newCollector } from '../src/worklog.mjs';
import { maskSaid } from '../src/worklogmask.mjs';

const A = '11111111-2222-4333-8444-555555555555';
const SESSION = '00000000-0000-4000-8000-0000000000aa';
const FIXTURE = fs.readFileSync(new URL('./fixtures/claude-transcript-bg.jsonl', import.meta.url), 'utf8').split(/\r?\n/).filter(Boolean);
const START = Date.parse('2027-01-01T10:00:00.000Z');
/** When the turn of the fixture ended. */
const DONE = START + 20500;
const SECRET = `ghp_${'a1B2c3D4e5F6'.repeat(3)}`;

/** One line of the main session. @param {string} text @param {number} t @param {any} [over] */
const says = (text, t, over = {}) => JSON.stringify({ isSidechain: false, message: { model: 'claude-test', role: 'assistant', content: [{ type: 'text', text }] }, type: 'assistant', timestamp: new Date(t).toISOString(), sessionId: SESSION, ...over });
/** An answer with a key that the last 4,000 characters cut in the middle. */
const overTheCut = () => { const t = `The key is ${SECRET} and it works. `; return t + 'word '.repeat(1000).slice(0, 4000 + t.indexOf('a1B2') + 4 - t.length); };

// ---- 1. The reader and the collector, with a clock of the test ----

/** A home, the folder of Claude Code, one job, and the log of its turn. */
async function bench(body) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-bglog-')));
  const kept = { ...process.env };
  Object.assign(process.env, { FOREMAN_HOME: path.join(root, 'home'), FOREMAN_TEST: '1', CLAUDE_CONFIG_DIR: path.join(root, 'claude') });
  delete process.env.FOREMAN_LOG_BATCH_MS;
  const projects = path.join(root, 'claude', 'projects');
  const file = path.join(projects, 'demo', `${SESSION}.jsonl`);
  const dir = jobDir('0a1b2c3d');
  for (const d of [path.dirname(file), dir, path.join(root, 'home', 'forge'), path.join(root, 'work')]) fs.mkdirSync(d, { recursive: true });
  const b = {
    root, projects, file, clock: START, given: file, session: SESSION, answer: '', raw: /** @type {any[]} */ ([]),
    /** Metorite says yes, or a new yes. */
    yes: (n = 1) => fs.writeFileSync(workLogYesFile(), JSON.stringify({ org: A, seat: 'seat', yes: n })),
    no: () => fs.rmSync(workLogYesFile(), { force: true }),
    add: (/** @type {string[]} */ ...l) => fs.appendFileSync(b.file, `${l.join('\n')}\n`),
    open() {
      const c = newCollector({ dir, log: { start: crypto.randomUUID(), org: A, seat: 'seat' }, env: {}, folder: path.join(root, 'work'), now: () => b.clock, mono: () => b.clock, stamp: () => 'seat' });
      const t = newTranscript({ since: START, take: (ev) => { b.raw.push(ev); c.take(ev.said, ev.steps); }, now: () => b.clock });
      b.t = t; b.c = c;
      return b;
    },
    look: (state = 'working', changedAt = b.clock) => b.t.look({ state, changedAt, sessionId: b.session, transcript: b.given, answer: b.answer, result: b.answer.slice(-4000), link: null }),
    /** The two looks of a turn that ended well, and the last read. */
    done(changedAt = b.clock) { b.look('done', changedAt); b.clock += 2000; b.look('done', changedAt); b.t.end(true); b.c.end(); return b.lines(); },
    /** What waits for Metorite. */
    lines: () => { b.c.end(); let n; try { n = fs.readdirSync(path.join(dir, 'worklog')); } catch { return []; } return n.sort((x, y) => parseInt(x, 10) - parseInt(y, 10)).flatMap((x) => JSON.parse(fs.readFileSync(path.join(dir, 'worklog', x), 'utf8')).lines); },
    said: () => b.lines().map((l) => l.said).filter(Boolean),
  };
  try { await body(b); } finally {
    for (const k of Object.keys(process.env)) if (!(k in kept)) delete process.env[k];
    Object.assign(process.env, kept);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}
const unit = (name, o, body = o) => test(name, body === o ? {} : o, () => bench(body));
const bare = (l) => { const { at: _, ...rest } = l; return rest; };
const EXPECTED = [
  { said: 'I read the two files first.' }, { k: 'read', n: 2, failed: 1 }, { k: 'agent', n: 1, failed: 0 }, { k: 'change', n: 1, failed: 0 },
  { k: 'test', n: 1, failed: 0 }, { said: 'The work is done. The tests pass.' },
];

unit('the transcript gives what the main session said and its steps, and nothing else', (b) => {
  b.yes(); b.open(); b.answer = 'LEAK-answer: the transcript has it already.';
  b.add(...FIXTURE); b.clock = DONE;
  assert.deepEqual(b.done().map(bare), EXPECTED);
  assert.doesNotMatch(JSON.stringify(b.lines()), /LEAK/);
  // The same lines, one at a time, as Claude Code writes them.
  assert.equal(FIXTURE.filter((l) => l.includes('LEAK')).length >= 25, true, 'the control: the fixture holds the markers');
});

unit('the lines come one look at a time, with each line one time', (b) => {
  b.yes(); b.open(); let n = 0;
  for (const l of FIXTURE) { const t = Date.parse(JSON.parse(l).timestamp); if (t > DONE + 1000) break; b.add(l); b.clock = START + 1000 * (n += 0.5); b.look(); }
  b.clock = DONE;
  assert.deepEqual(b.raw.flatMap((e) => e.said ?? []), EXPECTED.flatMap((l) => l.said ?? []));
  b.add(...FIXTURE.slice(-2));
  b.done();
  assert.deepEqual(b.lines().map(bare).filter((l) => l.said), EXPECTED.filter((l) => l.said));
  assert.equal(b.lines().filter((l) => l.k === 'read').reduce((a, l) => a + l.n, 0), 2);
});

unit('an old line, a sub-agent line, another session and a line with no good mark never leave', (b) => {
  b.yes(); b.open();
  const t = START + 1000;
  const bad = [
    says('LEAK', START - 1), says('LEAK', t, { isSidechain: true }), says('LEAK', t, { isSidechain: undefined }), says('LEAK', t, { isSidechain: 'false' }),
    says('LEAK', t, { sessionId: 'other' }), says('LEAK', t, { sessionId: undefined }), says('LEAK', t, { isMeta: true }), says('LEAK', t, { agentId: 'agent_01' }), says('LEAK', t, { timestamp: undefined }),
    says('LEAK', t, { timestamp: t }), says('LEAK', t, { timestamp: 'soon' }), says('LEAK', t, { parent_tool_use_id: 'tool_01' }), says('LEAK', t, { type: 'api-request-blob' }),
    says('LEAK', t, { type: 'user' }), says('LEAK', t, { isApiErrorMessage: true }), says('LEAK', t, { error: 'x' }), says('LEAK', t, { message: { model: '<synthetic>', content: [{ type: 'text', text: 'LEAK' }] } }),
    says('LEAK', t, { message: { content: 'LEAK' } }), 'LEAK no JSON', '"LEAK"', 'null', '[]', '',
  ];
  b.add(...bad, says('The control.', START), says('The last word.', DONE));
  b.clock = DONE;
  assert.deepEqual([b.done().map(bare), b.raw.length], [[{ said: 'The control.' }, { said: 'The last word.' }], 2]);
});

unit('no line after the cut leaves, and the cut goes away when the session works again', (b) => {
  b.yes(); b.open();
  b.add(says('One.', START + 1000)); b.clock = START + 2000; b.look();
  b.clock = START + 10000; b.look('done'); // the cut is 11 s
  b.add(says('Still the turn.', START + 11000), says('Two.', START + 11001));
  assert.deepEqual(b.raw.length, 1, 'the lines wait while the state says done');
  b.clock = START + 12000; b.look('working'); // it was no end
  assert.deepEqual(b.said(), ['One.', 'Still the turn.', 'Two.']);
  b.clock = START + 20000; b.look('done');
  // A person writes, and the state file changes again. The first look that said done holds.
  b.add(says('In time.', START + 21000), says('LEAK-late', START + 21001)); b.clock = START + 30000; b.look('done'); b.look('blocked');
  b.t.end(true); b.add(says('LEAK-later', START + 20500)); b.t.end(true); b.look('working'); b.t.look({ state: 'working' });
  assert.deepEqual(b.said(), ['One.', 'Still the turn.', 'Two.', 'In time.']);
});

for (const state of ['failed', 'stopped']) {
  unit(`the state "${state}" ends the turn too, and its answer is no said`, (b) => {
    b.yes(); b.open(); b.answer = 'LEAK-answer'; b.add(JSON.stringify({ type: 'mode', sessionId: SESSION })); b.clock = START + 5000;
    b.look(state); b.add(says('LEAK', START + 7000)); b.clock = START + 9000; b.t.end(false);
    assert.deepEqual(b.said(), []);
  });
}

unit('when Foreman ends the turn, no later line leaves', (b) => {
  b.yes(); b.open(); b.clock = START + 1000; b.look(); // the file is not there yet
  b.add(says('Before the stop.', START + 2000)); b.clock = START + 3000; b.t.close();
  b.add(says('LEAK', START + 3001)); b.clock = START + 9000; b.t.end(false);
  assert.deepEqual(b.said(), ['Before the stop.']);
});

/** What each bad place of a transcript gives. @type {Record<string,(b:any)=>void>} */
const PLACES = {
  'a path outside projects': (b) => { b.given = path.join(b.root, 'claude', `${SESSION}.jsonl`); fs.renameSync(b.file, b.given); },
  'a path that goes up from projects': (b) => { fs.renameSync(b.file, path.join(b.root, `${SESSION}.jsonl`)); b.given = `${b.projects}${path.sep}..${path.sep}..${path.sep}${SESSION}.jsonl`; },
  'a folder with a name that only starts as projects': (b) => { const d = `${b.projects}-other`; fs.mkdirSync(d); b.given = path.join(d, `${SESSION}.jsonl`); fs.renameSync(b.file, b.given); },
  'another file name': (b) => { b.given = path.join(path.dirname(b.file), 'other.jsonl'); fs.renameSync(b.file, b.given); },
  'the name of another session': (b) => { b.session = '00000000-0000-4000-8000-0000000000bb'; },
  'a session id that is a path': (b) => { b.session = `../demo/${SESSION}`; },
  'a relative path': (b) => { b.given = path.relative(process.cwd(), b.file); },
  'no path': (b) => { b.given = null; },
  'a file that is not there': (b) => { fs.rmSync(b.file); },
  'a folder in its place': (b) => { fs.rmSync(b.file); fs.mkdirSync(b.file); },
  ...(WIN ? {} : {
    'a link to a file outside': (b) => { const out = path.join(b.root, `${SESSION}.jsonl`); fs.renameSync(b.file, out); fs.symlinkSync(out, b.file); },
    'a link to another session': (b) => { const out = path.join(path.dirname(b.file), 'other.jsonl'); fs.renameSync(b.file, out); fs.symlinkSync(out, b.file); },
    'a folder that is a link to outside': (b) => { const d = path.join(b.root, 'far'); fs.renameSync(path.dirname(b.file), d); fs.symlinkSync(d, path.dirname(b.file)); },
  }),
};
for (const [what, move] of Object.entries(PLACES)) {
  unit(`${what} gives only the final answer`, (b) => {
    b.yes(); b.open(); b.add(says('LEAK', START + 1000)); move(b); b.answer = 'This is the final answer.';
    b.clock = START + 5000; b.look(); b.clock += 1000;
    assert.deepEqual(b.done().map(bare), [{ said: 'This is the final answer.' }]);
    assert.equal(transcriptPath(b.given, b.session), null);
  });
}

unit('a link to the folder of Claude Code is no problem, because both paths are real', { skip: WIN }, (b) => {
  b.add('{}'); const far = path.join(b.root, 'real-claude'); fs.renameSync(path.join(b.root, 'claude'), far); fs.symlinkSync(far, path.join(b.root, 'claude'));
  assert.equal(transcriptPath(b.file, SESSION), path.join(far, 'projects', 'demo', `${SESSION}.jsonl`));
  const other = path.join(path.dirname(b.file), 'other.jsonl'); fs.symlinkSync(b.file, other);
  assert.equal(transcriptPath(other, SESSION), null, 'the name that the state file gives counts too');
});

unit('a half line, a line of 300 KB, a broken letter and a shorter file break nothing', (b) => {
  b.yes(); b.open(); b.clock = START + 5000;
  const whole = Buffer.from(`${says('The word \u00e9\u{1F600} is whole.', START + 1000)}\n`);
  const half = whole.indexOf(0xf0) + 2; // in the middle of a letter
  fs.writeFileSync(b.file, whole.subarray(0, half)); b.look(); assert.equal(b.raw.length, 0);
  fs.appendFileSync(b.file, whole.subarray(half)); b.look(); assert.deepEqual(b.said(), ['The word \u00e9\u{1F600} is whole.']);
  const long = (/** @type {string} */ t) => says(t, START + 2000, { requestId: 'x'.repeat(300 * 1024) }); // a short text, so the mask alone keeps it
  b.add(long('LEAK-long'), says('After the long line.', START + 2000));
  b.look(); assert.equal(b.said().at(-1), 'After the long line.');
  // The long line comes in two halves, and its end can look like a line.
  const two = `${long('LEAK-long')}${says('LEAK-tail', START + 2000)}\n`;
  fs.appendFileSync(b.file, two.slice(0, 290 * 1024)); b.look(); fs.appendFileSync(b.file, two.slice(290 * 1024)); b.look();
  fs.appendFileSync(b.file, 'x'.repeat(290 * 1024)); b.look(); b.add(says('LEAK-rest', START + 2000)); b.look(); // the rest of a long line is no line
  b.add(says('Still here.', START + 3000)); b.look(); assert.equal(b.said().length, 3);
  // The file gets shorter, and then it grows again with other lines.
  fs.writeFileSync(b.file, `${says('LEAK-short', START + 4000)}\n`); b.look(); b.add(...Array.from({ length: 4000 }, () => says('LEAK-again', START + 4500)));
  b.answer = 'LEAK-answer'; b.clock = START + 6000; b.look();
  assert.deepEqual(b.done().map((l) => l.said), ['The word \u00e9\u{1F600} is whole.', 'After the long line.', 'Still here.']);
});

unit('the last line can have no end, and an unfinished one does not leave', (b) => {
  b.yes(); b.open(); b.add(says('One.', START + 1000)); fs.appendFileSync(b.file, says('Two.', START + 2000)); b.clock = START + 3000; b.look();
  assert.deepEqual(b.said(), ['One.']);
  assert.deepEqual(b.done().map((l) => l.said), ['One.', 'Two.']);
});

unit('a look reads 1 MB at most, and the last read 8 MB at most', (b) => {
  b.yes(); b.open(); b.clock = START + 5000;
  const pad = { requestId: 'x'.repeat(200 * 1024) }; const size = says('n', START + 1000, pad).length + 1;
  b.add(...Array.from({ length: 60 }, () => says('n', START + 1000, pad)));
  b.look(); assert.equal(b.raw.length, Math.floor(READ.LOOK / size));
  b.look(); assert.equal(b.raw.length, Math.floor((2 * READ.LOOK) / size));
  // The last read takes the end of the file, so the last words are there. What is between is lost.
  b.add(says('The last words.', START + 4000)); b.done();
  assert.equal(b.raw.length, Math.floor((2 * READ.LOOK) / size) + Math.floor(READ.END / size) + 1);
  assert.equal(b.raw.at(-1).said[0], 'The last words.');
});

unit('the last read starts in a line: the rest of that line is no line', (b) => {
  b.yes(); b.open(); b.clock = START + 5000;
  const fake = says('LEAK', START + 1000); const end = `${says('The last words.', START + 4000)}\n`;
  const fill = `${'x'.repeat(200 * 1024)}\n`.repeat(50);
  const rest = `${fake}\n${fill.slice(0, READ.END - fake.length - 1 - end.length - 1)}\n${end}`;
  assert.equal(rest.length, READ.END);
  fs.writeFileSync(b.file, `${'y'.repeat(1000)}${rest}`);
  b.done(); assert.deepEqual(b.said(), ['The last words.']);
});

unit('another path or another session later ends the log', async (b) => {
  const other = path.join(b.projects, 'demo2', `${SESSION}.jsonl`); fs.mkdirSync(path.dirname(other));
  for (const change of [() => { b.given = other; }, () => { b.session = 'other'; }, () => { b.given = null; }]) {
    Object.assign(b, { given: b.file, session: SESSION, raw: [], answer: '' }); fs.rmSync(b.file, { force: true });
    b.yes(); b.open(); b.add(says('One.', START + 1000)); b.clock = START + 2000; b.look(); assert.equal(b.raw.length, 1);
    fs.writeFileSync(other, `${says('LEAK', START + 1500)}\n`.repeat(9)); change(); b.add(says('LEAK', START + 2000)); b.look();
    Object.assign(b, { given: b.file, session: SESSION, answer: 'LEAK-answer' }); b.add(says('LEAK', START + 2000)); b.look(); b.done();
    assert.equal(b.raw.length, 1);
  }
});

unit('another session ends the log also before the first good path', (b) => {
  const B = '00000000-0000-4000-8000-0000000000bb'; const other = path.join(path.dirname(b.file), `${B}.jsonl`);
  for (const [first, second] of [[null, other], [null, null], [other, other]]) {
    Object.assign(b, { given: first, session: SESSION, raw: [], answer: '', clock: START + 1000 }); b.yes(); b.open(); b.look();
    fs.writeFileSync(other, `${says('LEAK', START + 1500, { sessionId: B })}\n`);
    Object.assign(b, { given: second, session: B, answer: 'LEAK-answer' }); b.clock = START + 2000; b.look(); b.done();
    assert.deepEqual(b.raw, [], `${first} ${second}`);
  }
  // The control: a session with no id yet gets its first one.
  Object.assign(b, { given: null, session: null, raw: [], answer: '', clock: START + 1000 }); b.open(); b.look();
  b.add(says('One.', START + 1500)); Object.assign(b, { given: b.file, session: SESSION }); b.clock = START + 2000; b.done();
  assert.deepEqual(b.raw.flatMap((e) => e.said), ['One.']);
});

unit('a short done at the start does not end the log, and a real one stays the end', (b) => {
  const early = (/** @type {string} */ next) => {
    Object.assign(b, { raw: [], answer: '', clock: START + 1000 }); fs.rmSync(b.file, { force: true }); b.yes(); b.open();
    b.add(says('the prompt', START + 100, { type: 'user' })); b.look('done');
    b.add(says('The work.', START + 5000)); b.answer = 'The work.'; b.clock = START + 6000; b.look(next); b.clock += 1000; b.t.end(true);
    return b.raw.flatMap((e) => e.said ?? []);
  };
  assert.deepEqual(early('done'), ['The work.']); assert.deepEqual(early('blocked'), ['The work.']);
  // All lines came before the first look, so no read saw them yet. A person then writes.
  for (const next of ['done', 'blocked']) {
    Object.assign(b, { raw: [], answer: '', clock: START + 1000 }); fs.rmSync(b.file); b.yes(); b.open();
    b.add(says('The work.', START + 900)); b.look('done'); b.add(says('LEAK-person', START + 5000)); b.clock = START + 6000; b.look(next); b.t.end(true);
    assert.deepEqual(b.raw.flatMap((e) => e.said ?? []), ['The work.'], next);
  }
});

unit('another file in the same place ends the log', { skip: WIN }, (b) => {
  b.yes(); b.open(); b.add(says('One.', START + 1000)); b.clock = START + 2000; b.look();
  const next = path.join(b.root, 'next'); fs.writeFileSync(next, `${says('LEAK', START + 1500)}\n`.repeat(9)); fs.renameSync(next, b.file);
  b.look(); b.done(); assert.equal(b.raw.length, 1);
});

unit('a yes in the middle sends only later lines, also of lines that wait', (b) => {
  b.open();
  b.add(says('LEAK-1', START + 1000)); b.clock = START + 2000; b.look();
  b.add(says('LEAK-2', START + 3000)); // no look saw this line before the yes
  const pad = { requestId: 'x'.repeat(200 * 1024) }; b.add(...Array.from({ length: 12 }, () => says('LEAK-3', START + 3000, pad)));
  b.clock = START + 4000; b.yes(1); b.look();
  b.add(says('After the yes.', START + 5000)); b.clock = START + 6000; b.look(); b.look(); b.look();
  assert.deepEqual(b.said(), ['After the yes.']);
  b.no(); b.add(says('LEAK-4', START + 7000)); b.clock = START + 8000; b.look(); // off
  b.add(says('LEAK-5', START + 8500)); b.clock = START + 9000; b.yes(2); b.look(); // and on again, with a new number
  b.add(says('After the new yes.', START + 10000)); b.clock = START + 11000;
  b.done(); assert.deepEqual(b.said(), ['After the yes.', 'After the new yes.']);
});

unit('a yes after the last words sends nothing, also not the final answer', (b) => {
  b.open(); b.add(says('LEAK-last', START + 1000)); b.answer = 'LEAK-answer'; b.clock = START + 2000; b.look();
  b.clock = START + 3000; b.look('done'); b.yes(); b.clock += 2000; b.look('done', START + 3000); b.t.end(true);
  assert.deepEqual(b.lines(), []);
});

unit('a yes that comes between the two reads of one line lets no older line out', (b) => {
  const c = newCollector({ dir: jobDir('0a1b2c3d'), log: { start: crypto.randomUUID(), org: A, seat: 'seat' }, env: {}, folder: b.root, now: () => b.clock, mono: () => b.clock, stamp: () => 'seat' });
  b.c = c;
  const run = (/** @type {string|null} */ given) => {
    const t = newTranscript({ since: START, take: (ev) => { b.yes(); c.take(ev.said, ev.steps); }, now: () => b.clock, yes: () => null });
    const st = { state: 'working', changedAt: START + 2000, sessionId: SESSION, transcript: given, answer: 'LEAK-answer', result: '', link: null };
    b.clock = START + 2000; t.look(st); t.look({ ...st, state: 'done' }); t.end(true); c.end();
  };
  b.add(says('LEAK-line', START + 1000)); run(b.file); run(null);
  assert.deepEqual(b.lines(), []);
});

unit('the same with no transcript: an answer from before the yes stays here', (b) => {
  b.given = null; b.open(); b.answer = 'LEAK-answer'; b.clock = START + 3000; b.look('done'); b.clock += 1000; b.yes(); b.look('done', START + 3000); b.t.end(true);
  assert.deepEqual(b.lines(), []);
});

unit('the final answer goes only when the turn ended well and the transcript held no text and no error', (b) => {
  const run = (/** @type {{lines?:string[],state?:string,ok?:boolean,answer?:string,later?:string,after?:string}} */ o) => {
    Object.assign(b, { raw: [], clock: START + 1000 }); fs.rmSync(b.file, { force: true }); b.yes(); b.open();
    b.add(...(o.lines ?? ['{}'])); b.answer = o.answer ?? 'The answer.'; b.look();
    b.clock = START + 9000; b.look(o.state ?? 'done'); if (o.after) b.add(o.after); if (o.later) { b.answer = o.later; b.clock += 5000; b.look('done'); }
    b.t.end(o.ok ?? true); return b.raw.flatMap((e) => e.said ?? []);
  };
  assert.deepEqual(run({}), ['The answer.']);
  assert.deepEqual(run({ later: 'LEAK: an answer to a person, after the cut' }), ['The answer.']);
  assert.deepEqual(run({ ok: false }), []);
  assert.deepEqual(run({ answer: ' ' }), []);
  // A line from before the turn, and a line of the system, are no word of this turn.
  assert.deepEqual(run({ lines: [says('LEAK-old', START - 1), says('LEAK', START + 2000, { type: 'system', error: 'x' })] }), ['The answer.']);
  // The state file also holds the error of the API as the answer. It can name an organization.
  assert.deepEqual(run({ lines: [says('API Error: LEAK', START + 2000, { isApiErrorMessage: true })], answer: 'LEAK' }), []);
  assert.deepEqual(run({ after: says('API Error: LEAK', START + 20000, { isApiErrorMessage: true }), answer: 'LEAK' }), [], 'also when its line comes after the cut');
  assert.deepEqual(run({ lines: ['{}'], answer: 'API Error: 403 LEAK' }), []);
  assert.deepEqual(run({ lines: [says('A text.', START + 2000)], answer: 'LEAK' }), ['A text.']);
});

unit('a key that lies over the 4,000 cut arrives masked, and an answer over 64 KB does not arrive', (b) => {
  const answer = overTheCut(); const tail = SECRET.slice(8);
  assert.ok(answer.slice(-4000).startsWith(tail), 'the cut is in the key');
  assert.ok(maskSaid(answer.slice(-4000))?.includes(tail), 'the control: no mask knows the rest of the key');
  b.given = null; b.yes(); b.open(); b.answer = answer; b.clock = START + 1000;
  const [{ said }] = b.done();
  assert.match(said, /^The key is <secret removed> and it works\. word/);
  Object.assign(b, { raw: [], answer: 'word '.repeat(14000) }); b.open(); b.done();
  assert.deepEqual([b.raw.length, b.lines().map((l) => l.said)], [1, [said]], 'the log tried it, and the mask dropped it');
});

unit('an error of the log stays in the log', (b) => {
  b.yes(); b.open();
  const t = newTranscript({ since: START, take: () => { throw new Error('a full disk'); }, now: () => b.clock });
  b.add(says('One.', START + 1000), says('Two.', START + 1000)); b.clock = START + 2000;
  const st = { state: 'done', changedAt: b.clock, sessionId: SESSION, transcript: b.file, answer: 'x', result: 'x', link: null };
  t.look({ ...st, state: 'working' }); t.look(st); t.end(true);
});

test('source: -p and --bg share the blocks, and the log never gets the short answer', () => {
  const code = (f) => fs.readFileSync(new URL(`../src/${f}`, import.meta.url), 'utf8');
  const all = fs.readdirSync(new URL('../src', import.meta.url)).filter((f) => f.endsWith('.mjs'));
  assert.deepEqual(all.filter((f) => /'tool_result'/.test(code(f))), ['adapters.mjs'], 'one function reads the blocks');
  assert.deepEqual(code('transcript.mjs').match(/\.result\b|slice\(-|maskSaid|write\w*\(|append\w*\(/g), null);
  assert.match(code('bg.mjs'), /answer: result,/);
  assert.equal(getAdapter('claude').parse(says('A line of a transcript is no line of -p.', START))?.said, undefined);
});

// ---- 2. Real processes: bgsupervisor.mjs with a fake claude of this file ----

const BG = fileURLToPath(new URL('../src/bgsupervisor.mjs', import.meta.url));
const FAKE = `
const fs = require('fs'), path = require('path'), a = process.argv.slice(2), root = process.env.FAKE_ROOT;
const at = path.join(process.env.CLAUDE_CONFIG_DIR, 'jobs', '0badcafe', 'state.json');
const set = (o) => { fs.writeFileSync(at + '.new', JSON.stringify(o)); fs.renameSync(at + '.new', at); };
if (a[0] === 'stop') { if (fs.existsSync(path.join(root, 'late'))) fs.appendFileSync(JSON.parse(fs.readFileSync(at)).linkScanPath, fs.readFileSync(path.join(root, 'late'), 'utf8').replace('NOW', new Date().toISOString()));
  set({ ...JSON.parse(fs.readFileSync(at)), state: 'stopped' }); process.exit(0); }
if (a[0] === '--bg') { if (fs.existsSync(path.join(root, 'untrusted'))) { console.error('Workspace not trusted.'); process.exit(1); }
  fs.mkdirSync(path.dirname(at), { recursive: true }); set(JSON.parse(fs.readFileSync(path.join(root, 'state')))); console.log('backgrounded \\u00b7 0badcafe \\u00b7 fake'); process.exit(0); }
console.log(JSON.stringify({ type: 'assistant', parent_tool_use_id: null, message: { content: [{ type: 'text', text: 'From the headless start.' }] } }));
console.log(JSON.stringify({ type: 'result', result: 'x' }));
`;
/** One job of bgsupervisor.mjs. Its session works until the test says another state. */
const real = (name, body) => test(name, { timeout: 120000 }, () => bench(async (b) => {
  saveRunner(newToken());
  fs.writeFileSync(workLogYesFile(), JSON.stringify({ org: A, seat: runnerStamp(), yes: 1 }));
  const dir = jobDir('1a2b3c4d'); fs.mkdirSync(dir, { recursive: true });
  const fake = path.join(b.root, 'fake.cjs'); fs.writeFileSync(fake, FAKE);
  const state = { state: 'working', sessionId: SESSION, linkScanPath: b.file };
  const stateFile = path.join(b.root, 'claude', 'jobs', '0badcafe', 'state.json');
  let child;
  const r = {
    ...b, dir, state, sess: (/** @type {any} */ o) => { fs.writeFileSync(`${stateFile}.t`, JSON.stringify(Object.assign(state, o))); fs.renameSync(`${stateFile}.t`, stateFile); return fs.statSync(stateFile).mtimeMs; },
    job: () => { try { return JSON.parse(fs.readFileSync(path.join(dir, 'job.json'), 'utf8')); } catch { return {}; } },
    result: () => JSON.parse(fs.readFileSync(path.join(dir, 'result.json'), 'utf8')),
    batches: () => { try { return fs.readdirSync(path.join(dir, 'worklog')).filter((n) => n.endsWith('.json')).map((n) => JSON.parse(fs.readFileSync(path.join(dir, 'worklog', n), 'utf8'))).sort((x, y) => x.seq - y.seq); } catch { return []; } },
    said: () => r.batches().flatMap((x) => x.lines).map((l) => l.said).filter(Boolean),
    async begin(more = {}) {
      fs.writeFileSync(path.join(b.root, 'state'), JSON.stringify(state));
      const spec = { agent: 'claude', turn: 1, command: process.execPath, prefix: [fake], args: [fake, '--bg'], cwd: path.join(b.root, 'work'), stdin: 'LEAK-prompt', session: null, mode: null, politeMs: null,
        limits: { maxLogBytes: 1e6, maxLineBytes: 1e5 }, log: { start: crypto.randomUUID(), org: A, seat: runnerStamp() }, ...more };
      fs.writeFileSync(path.join(dir, 'spec.json'), JSON.stringify({ ...spec, fallback: { ...spec, args: [fake, '-p'] } }));
      child = spawn(process.execPath, [BG, dir], { stdio: 'ignore', windowsHide: true, env: { ...process.env, FAKE_ROOT: b.root, PWD: '', OLDPWD: '', DEMO_TOKEN: 'correct-horse-battery', FOREMAN_BG_POLL_MS: '150', FOREMAN_BG_SILENT_MS: '8000', FOREMAN_LOG_BATCH_MS: '150' } });
      r.ended = new Promise((ok) => child.once('exit', ok));
    },
  };
  try { await body(r); } finally { if (child && child.exitCode === null) { child.kill(); await r.ended; } }
}));

real('a job of the background start sends its lines, and a line of a person before or after the turn stays here', async (r) => {
  r.add(says('LEAK-old', Date.now() - 1));
  await r.begin(); await until(() => r.job().bgId);
  r.add(says('The first words.', Date.now())); await until(() => r.said().includes('The first words.'));
  r.add(says(`The last words, with correct-horse-battery in ${path.join(r.root, 'work', 'a.ts')} here.`, Date.now()));
  const t = r.sess({ state: 'done', output: { result: 'LEAK-answer' } });
  r.add(says('LEAK-person', t + 1500));
  await r.ended;
  assert.deepEqual(r.said(), ['The first words.', 'The last words, with <secret removed> in a.ts here.'], 'the mask knows the variables and the folder of the job');
  assert.deepEqual([r.job().status, r.result().status, r.batches().map((x) => x.seq)], ['done', 'done', r.batches().map((_, i) => i)]);
});

real('a stop: what the session still says after it stays here', async (r) => {
  fs.writeFileSync(path.join(r.root, 'late'), `${says('LEAK-late', 0).replace(new Date(0).toISOString(), 'NOW')}\n`);
  await r.begin(); await until(() => r.job().bgId);
  r.add(says('Before the stop.', Date.now())); await until(() => r.said().length);
  fs.writeFileSync(path.join(r.dir, 'stop.1.req'), ''); await r.ended;
  assert.match(fs.readFileSync(r.file, 'utf8'), /LEAK-late/, 'the control: the line is there');
  assert.deepEqual([r.said(), r.job().status], [['Before the stop.'], 'stopped']);
});

real('with no good transcript the whole answer is masked first', async (r) => {
  const answer = overTheCut(); r.state.linkScanPath = path.join(r.root, `${SESSION}.jsonl`); fs.writeFileSync(r.state.linkScanPath, `${says('LEAK', Date.now() + 60000)}\n`);
  await r.begin(); await until(() => r.job().bgId); r.sess({ state: 'done', output: { result: answer } }); await r.ended;
  const [said, more] = r.said();
  assert.equal(more, undefined); assert.match(said, /^The key is <secret removed> and it works\./);
  assert.ok(!said.includes(SECRET.slice(8)));
  assert.equal(bgState('0badcafe')?.result.length, 4000, 'the person of this machine still gets the short one');
});

real('a folder with no trust: the headless start has the one log of the job', async (r) => {
  fs.writeFileSync(path.join(r.root, 'untrusted'), '');
  await r.begin(); await r.ended;
  assert.deepEqual([r.said(), r.batches().map((x) => x.seq), r.job().status], [['From the headless start.'], [0], 'done']);
});

real('a log that cannot be written or read changes nothing of the job', async (r) => {
  fs.writeFileSync(path.join(r.dir, 'worklog'), ''); fs.mkdirSync(r.file);
  await r.begin(); await until(() => r.job().bgId); await sleep(400); r.sess({ state: 'done', output: { result: 'The result.' } }); await r.ended;
  assert.deepEqual([r.job().status, r.result().text, r.said()], ['done', 'The result.', []]);
});

for (const [what, more] of /** @type {[string,any][]} */ ([['a job with no order', { log: undefined }], ['a later turn of an order job', { turn: 2 }]])) real(`${what} has no log`, async (r) => {
  await r.begin(more); await until(() => r.job().bgId); r.add(says('LEAK', Date.now())); await sleep(500); r.sess({ state: 'done', output: { result: 'LEAK' } }); await r.ended;
  assert.equal(r.job().status, 'done'); assert.equal(fs.existsSync(path.join(r.dir, 'worklog')), false);
});

// ---- 3. An order of Metorite, with `remoteControl` on ----

world('a background job of an order: Metorite gets the final answer as one line', { extraEnv: { FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_BG_POLL_MS: '200', FOREMAN_BG_SILENT_MS: '8000', FOREMAN_LOG_BATCH_MS: '200', FOREMAN_LOG_WAIT_MS: '200' } }, async (f) => {
  const project = '0aaaaaaa-2222-4333-8444-555555555555'; const runnerToken = newToken();
  const answer = (start = []) => f.set({ sync: { answer: { start, stop: [], wait_s: 5 } } });
  installFake(f.bin, 'claude', 'fake-claude-mcp.cjs');
  f.set({ runnerToken, who: { organization_id: A }, log: {} }); answer();
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: A });
  assert.equal(f.run(['allow', f.work, '--project', project, '--label', 'Work'], { env: PERSON }).code, 0);
  assert.equal(f.run(['config', 'remoteControl', 'on'], { env: PERSON }).code, 0);
  saveRunner(runnerToken); f.start(['watch']);
  await until(() => fs.existsSync(path.join(f.home, 'forge', 'worklog.json')), 30000);
  const order = { start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: project, agent: 'claude', folder: 'Work', kind: 'work' };
  answer([order]); await until(() => f.jobs().find((j) => j.task === order.task_id), 40000); answer();
  const rows = () => f.calls().filter((c) => c.row).map((c) => c.row);
  await until(() => rows().length, 40000); await sleep(1000);
  assert.ok(f.records().some((r) => r.bg), 'the control: it was a background start');
  assert.deepEqual(rows().map((r) => [r.start_id, r.seq, r.lines.map((l) => l.said)]), [[order.start_id, 0, ['reply of the session']]]);
});
