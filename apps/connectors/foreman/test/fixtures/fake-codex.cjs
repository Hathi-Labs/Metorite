// A fake `codex`. SYNTHETIC: it follows the event shapes on the vendor page.
const fs = require('fs');
const a = process.argv.slice(2);
if (a[0] === '--version') { console.log('codex-fake 0.0.1'); process.exit(0); }
let prompt = '';
process.stdin.on('data', (d) => { prompt += d; });
process.stdin.on('end', () => {
  if (process.env.FAKE_RECORD) fs.appendFileSync(process.env.FAKE_RECORD, JSON.stringify({ agent: 'codex', argv: a, prompt }) + '\n');
  const out = (o) => fs.writeSync(1, JSON.stringify(o) + '\n');
  out({ type: 'thread.started', thread_id: /BADSESSION/.test(prompt) ? '--evil' : 'thread-xyz' });
  const ms = (/SLEEP (\d+)/.exec(prompt) || [0, 0])[1];
  setTimeout(() => {
    out({ type: 'item.completed', item: { id: 'item_1', type: 'agent_message', text: 'codex says hi' } });
    out({ type: 'turn.completed', usage: {} });
  }, Number(ms));
});
