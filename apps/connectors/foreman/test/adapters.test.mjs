import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { ADAPTERS } from '../src/adapters.mjs';
import { findProgram, launchable } from '../src/resolve.mjs';
import { sandbox, WIN } from './helpers.mjs';

const by = (id) => ADAPTERS.find((a) => a.id === id);

test('claude parser reads init, text, question, limit and result lines', () => {
  const p = by('claude').parse;
  assert.deepEqual(p('{"type":"system","subtype":"init","session_id":"s1"}'), { sessionId: 's1' });
  assert.equal(p('{"type":"assistant","message":{"content":[{"type":"text","text":"hi"}]}}').text, 'hi');
  assert.match(p('{"type":"assistant","message":{"content":[{"type":"tool_use","name":"AskUserQuestion","input":{"questions":[{"question":"Which?"}]}}]}}').question, /Which/);
  assert.match(p('{"type":"rate_limit_event","rate_limit_info":{"status":"rejected"}}').limit, /rejected/);
  assert.equal(p('{"type":"result","is_error":false,"result":"ok","session_id":"s1"}').done, true);
  assert.match(p('{"type":"result","is_error":true,"result":"Usage limit reached"}').limit, /limit/i);
  assert.equal(p('not json at all').text, 'not json at all');
  assert.equal(p('{"type":"stream_event"}'), null);
});

test('claude parser keeps the reset time of a limit, and a warning is no limit', () => {
  const p = (info) => by('claude').parse(JSON.stringify({ type: 'rate_limit_event', rate_limit_info: info }));
  const at = Date.UTC(2026, 11, 30, 15);
  for (const v of [at / 1000, at, new Date(at).toISOString()]) assert.equal(p({ status: 'rejected', resetsAt: v }).limitReset, at, String(v));
  for (const v of [undefined, null, 0, -5, 'soon', {}, [at], true, 1e300]) {
    const ev = p({ status: 'rejected', resetsAt: v });
    assert.match(ev.limit, /rejected/);
    assert.ok(!('limitReset' in ev), String(v));
  }
  assert.equal(p({ status: 'rejected', resetsAt: at / 1000, isUsingOverage: true }), null, 'credits pay, so the work goes on');
  assert.match(p({ status: 'rejected', isUsingOverage: false }).limit, /rejected/);
  for (const status of ['allowed', 'allowed_warning']) assert.equal(p({ status, resetsAt: at / 1000 }), null, status);
});

test('codex parser reads the events of the vendor page', () => {
  const p = by('codex').parse;
  assert.equal(p('{"type":"thread.started","thread_id":"t1"}').sessionId, 't1');
  assert.equal(p('{"type":"item.completed","item":{"type":"agent_message","text":"hello"}}').text, 'hello');
  assert.equal(p('{"type":"turn.completed","usage":{}}').done, true);
  assert.match(p('{"type":"turn.failed","error":{"message":"rate limit hit"}}').error, /rate limit/);
  assert.equal(p('{"type":"item.started","item":{"type":"command_execution"}}'), null);
});

test('gemini and antigravity parsers read their documented event names', () => {
  const g = by('gemini').parse;
  assert.equal(g('{"type":"init","session_id":"g1"}').sessionId, 'g1');
  assert.equal(g('{"type":"message","role":"assistant","content":"yo"}').text, 'yo');
  assert.equal(g('{"type":"result","status":"success"}').done, true);
  assert.ok(g('{"type":"result","status":"error","error":{"message":"bad"}}').error);
  const a = by('antigravity').parse;
  const r = a('{"result":{"conversation_id":"c1","status":"done","response":"fine"}}');
  assert.equal(r.sessionId, 'c1');
  assert.equal(r.text, 'fine');
  assert.ok(a('{"result":{"conversation_id":"c1","error":"boom"}}').error);
});

test('a CLI with no confirmed shape is read as text lines', () => {
  const p = by('opencode').parse;
  assert.equal(p('plain line').text, 'plain line');
  assert.equal(p('{"sessionID":"o1","text":"x"}').sessionId, 'o1');
});

test('rule 1: a Windows .cmd shim of each npm shape resolves to the real target', { skip: !WIN }, () => {
  const sb = sandbox();
  try {
    // Shape 1: points at a native exe (the claude shape).
    const exeDir = path.join(sb.bin, 'node_modules', 'pkg', 'bin');
    fs.mkdirSync(exeDir, { recursive: true });
    fs.writeFileSync(path.join(exeDir, 'tool.exe'), 'x');
    fs.writeFileSync(path.join(sb.bin, 'tool1.cmd'), '@ECHO off\r\nSETLOCAL\r\nCALL :find_dp0\r\n"%dp0%\\node_modules\\pkg\\bin\\tool.exe"   %*\r\n');
    assert.equal(launchable(path.join(sb.bin, 'tool1.cmd')).command, path.join(exeDir, 'tool.exe'));
    // Shape 2: points at a js loader that node runs (the copilot shape).
    fs.writeFileSync(path.join(exeDir, 'loader.js'), '');
    fs.writeFileSync(path.join(sb.bin, 'tool2.cmd'), '@ECHO off\r\nendLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\\node_modules\\pkg\\bin\\loader.js" %*\r\n');
    const l = launchable(path.join(sb.bin, 'tool2.cmd'));
    assert.equal(l.command, process.execPath);
    assert.deepEqual(l.prefix, [path.join(exeDir, 'loader.js')]);
    // A shim with no target is refused with a sentence, never run through a shell.
    fs.writeFileSync(path.join(sb.bin, 'tool3.cmd'), '@ECHO off\r\necho hi\r\n');
    assert.throws(() => launchable(path.join(sb.bin, 'tool3.cmd')), /with no shell.*agents\.json/);
    assert.equal(findProgram('tool1', { PATH: sb.bin, PATHEXT: '.EXE;.CMD' }), path.join(sb.bin, 'tool1.CMD'));
  } finally { sb.cleanup(); }
});

test('findProgram skips an extensionless sh shim on Windows and finds an executable on POSIX', () => {
  const sb = sandbox();
  try {
    const f = findProgram('claude', { PATH: sb.bin, PATHEXT: '.EXE;.CMD' });
    assert.ok(f && path.basename(f).toLowerCase().startsWith('claude'));
    assert.equal(findProgram('does-not-exist', { PATH: sb.bin, PATHEXT: '.EXE;.CMD' }), null);
  } finally { sb.cleanup(); }
});
