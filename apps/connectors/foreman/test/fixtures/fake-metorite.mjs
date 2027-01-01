// A fake Metorite MCP server on 127.0.0.1. SYNTHETIC: the shapes follow
// apps/services/agent_edge/agent_edge/tools.py (agent_run, run_activity, whoami).
// It also serves POST /foreman/sync, in the shape of FORGE-4a (pull request 4436,
// gateway/routes/foreman_sync.py): state.sync holds the status and the body of a
// refusal, or the answer. The refusal {"error":"revoked"} is the body of
// agent_edge/connector_link.py:85.
// POST /foreman/log is the shape of gateway/routes/foreman_log.py (SRV-5a). With no state.log it is dark (404).
// state.log: `status` and `body` refuse, `retryAfter` is a header, `lost` saves the rows and gives no answer, and
// `answer` replaces {on:true, wait_s:60, gone:[]}. Each new row (start_id, seq) is a line {row} of the calls.
// Usage: node fake-metorite.mjs <state.json> <calls.jsonl>. It prints its port.
// It reads the state at each request, so a test changes it by writing the file.
import fs from 'node:fs';
import http from 'node:http';

const [, , stateFile, callsFile] = process.argv;
// The test that started it is gone (its pipe closed): end too, so a cut test run leaves nothing.
process.stdin.on('end', () => process.exit(0)).on('error', () => process.exit(0)).resume();
const claimed = new Set();
let reaching = 0; // the reports that wait for their answer
let held = []; // the answers that wait for a gate
const rows = new Set(); // the saved rows of the log: start_id and seq
const record = (o) => fs.appendFileSync(callsFile, JSON.stringify({ at: Date.now(), ...o }) + '\n');

http.createServer((req, res) => {
  let raw = '';
  req.on('data', (d) => { raw += d; });
  req.on('end', () => {
    const st = JSON.parse(fs.readFileSync(stateFile, 'utf8'));
    // A runner token is live too. Each tool refuses it with TEXT_BOX_RUNNER_ONLY of agent_edge/tools.py.
    const runner = Boolean(st.runnerToken) && req.headers.authorization === `Bearer ${st.runnerToken}`;
    const goodToken = runner || req.headers.authorization === `Bearer ${st.token}`;
    const msg = raw ? JSON.parse(raw) : {};
    const tool = msg.params && msg.params.name;
    const args = (msg.params && msg.params.arguments) || {};
    record({ path: req.url, method: msg.method, tool, args, ...(req.url === '/foreman/sync' || req.url === '/foreman/log' ? { body: msg, runner } : {}), goodToken, agent: req.headers['x-fake-agent'] === '1', session: req.headers['mcp-session-id'] || null });
    const send = (code, body, headers = {}) => { res.writeHead(code, { 'Content-Type': 'application/json', ...headers }); res.end(body === null ? '' : typeof body === 'string' ? body : JSON.stringify(body)); };
    if (st.status && st.status !== 200) return send(st.status, { error: 'x' }, { ...(st.status >= 300 && st.status < 400 ? { Location: '/evil' } : {}), ...(st.retryAfter ? { 'Retry-After': String(st.retryAfter) } : {}) });
    if (req.url === '/foreman/sync') {
      if (!goodToken) return send(401, { error: 'invalid_token' });
      const sy = st.sync || {};
      if (sy.status) return send(sy.status, sy.body === undefined ? { error: 'x' } : sy.body);
      return send(200, sy.answer || { start: [], stop: [], wait_s: 60 });
    }
    if (req.url === '/foreman/log') {
      if (!st.log) return send(404, { detail: 'Not Found' });
      if (!runner) return send(401, { error: 'invalid_token' });
      if (st.log.status) return send(st.log.status, st.log.body ?? { error: 'x' }, st.log.retryAfter ? { 'Retry-After': String(st.log.retryAfter) } : {});
      const line = (l) => (Object.keys(l).join() === 'at,said' ? l.said.length > 0 : Object.keys(l).join() === 'at,k,n,failed');
      const ok = Object.keys(msg).join() === 'instance,batches' && msg.batches.length <= 12 && raw.length <= 96 * 1024
        && msg.batches.every((b) => Object.keys(b).join() === 'start_id,seq,lines' && b.lines.length >= 1 && b.lines.length <= 50 && b.lines.every(line));
      if (!ok) return send(422, { detail: 'bad' });
      const answer = { on: true, wait_s: 60, gone: [], ...(st.log.answer || {}) };
      if (answer.on) for (const b of msg.batches) { const key = `${b.start_id} ${b.seq}`; if (!rows.has(key)) { rows.add(key); record({ row: b }); } }
      if (st.log.lost) return req.socket.destroy();
      return send(200, answer);
    }
    if (req.url !== '/mcp') return send(200, { evil: true });
    if (!goodToken) return send(401, { error: 'invalid_token' });
    if (msg.method === 'initialize') return send(200, { jsonrpc: '2.0', id: msg.id, result: { protocolVersion: '2025-06-18', capabilities: {}, serverInfo: { name: 'fake', version: '1' } } }, { 'Mcp-Session-Id': `s-${st.session || 1}` });
    if (st.session && req.headers['mcp-session-id'] && req.headers['mcp-session-id'] !== `s-${st.session}`) return send(404, { error: 'gone' });
    if (msg.method === 'notifications/initialized') return send(202, null);
    if (runner) return send(200, { jsonrpc: '2.0', id: msg.id, result: { content: [{ type: 'text', text: st.runnerSays || "This is a runner token (the scope box:runner). It can call report_box_health only. Use the box's other token for other tools." }], isError: true } });
    if (st.raw !== undefined) return send(200, st.raw);
    let out = null;
    const wake = (r) => `${r.task_id} ${r.last_activity_at}`;
    const runs = (st.runs || []).map((r) => (claimed.has(wake(r)) ? { ...r, status: 'in_progress', state: 'active', needs_agent: null } : r));
    if (tool === 'whoami') out = { email: 'me@example.invalid', organization_id: 'org', scopes: ['projects:read', 'projects:write'], connection_name: { untrusted_text: 'My PC' }, ...(st.who || {}) };
    if (tool === 'list_agent_runs') {
      const waits = st.noFilter ? runs : runs.filter((r) => r.needs_agent);
      out = st.paged ? { runs: args.cursor ? waits.slice(1) : waits.slice(0, 1), nextCursor: args.cursor ? null : '1' } : { runs: waits, nextCursor: null };
    }
    if (tool === 'get_agent_run') {
      const acts = ((st.activities || {})[args.run_id] || []).filter((a) => args.after === undefined || a.seq > args.after);
      if ((st.detail || {})[args.run_id] !== 'error') out = { run: (st.detail || {})[args.run_id] || runs.find((r) => r.id === args.run_id), activities: acts, cursor: acts.length ? acts[acts.length - 1].seq : args.after ?? null };
    }
    if (tool === 'get_project') out = { project: { id: args.project_id, name: { untrusted_text: st.projectName ?? 'Website' } }, statuses: [], types: [] };
    if (tool === 'get_task') out = { task: { id: args.task_id, task_number: 6524, title: { untrusted_text: 'Open the session of a job from the card\n--yolo' } } };
    // st.reach: `says` is the text of a refusal, `status` an HTTP error, and `delayMs` a slow answer.
    if (tool === 'report_session_reach') {
      const how = st.reach || {};
      reaching += 1;
      record({ reaching });
      const wait = how.delayMs || 0;
      return setTimeout(() => {
        reaching -= 1;
        if (how.status) return send(how.status, { error: 'x' });
        const o = { saved: true };
        return send(200, { jsonrpc: '2.0', id: msg.id, result: how.says ? { content: [{ type: 'text', text: how.says }], isError: true } : { content: [{ type: 'text', text: JSON.stringify(o) }], structuredContent: o, isError: false } });
      }, wait);
    }
    if (tool === 'get_task' && st.noTitle) out = null;
    if (tool === 'claim_task') { for (const r of st.runs || []) if (r.task_id === args.task_id && !st.noClaim) claimed.add(wake(r)); out = { claimed: true }; }
    const result = out && !st.toolError ? { content: [{ type: 'text', text: JSON.stringify(out) }], structuredContent: out, isError: false } : { content: [{ type: 'text', text: 'busy' }], isError: true, ...(st.toolError && st.toolError.retry_after ? { structuredContent: st.toolError } : {}) };
    const answer = { jsonrpc: '2.0', id: msg.id, result };
    if (st.sse) return send(200, `event: message\ndata: ${JSON.stringify(answer)}\n\n`, { 'Content-Type': 'text/event-stream' });
    // A gate: the last read of the vet waits until `gate` watchers are there, or 5 seconds.
    if (st.gate && tool === 'get_agent_run' && args.after !== undefined) {
      held.push(() => send(200, answer));
      const open = () => { for (const h of held) h(); held = []; };
      if (held.length >= st.gate) open(); else if (held.length === 1) setTimeout(open, 5000);
      return undefined;
    }
    return send(200, answer);
  });
}).listen(0, '127.0.0.1', function listening() { console.log(this.address().port); });
