// Serve the Foreman screen on a SANDBOX home with the fixture of the Machines view. For captures and a look by hand.
// Usage: node test/fixtures/serve-machines.mjs [port] [--empty|--404]
// It prints one URL with a one-time code. Open it in a browser. Ctrl-C stops it and removes the sandbox.
// No network call is made: the map reader returns the fixture, with the times moved to now.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sandbox } from '../helpers.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const port = Number(args.find((a) => /^\d+$/.test(a))) || 47890;
const sb = sandbox({ allow: true });
Object.assign(process.env, sb.env);
const { saveConnection } = await import('../../src/connection.mjs');
const { startScreen } = await import('../../src/screen/server.mjs');
const { MetoriteError } = await import('../../src/metorite.mjs');
saveConnection({ token: 'mbt_' + 'A'.repeat(43), email: 'alice@example.com', machine: 'dev-pc' });
const fx = JSON.parse(fs.readFileSync(path.join(here, 'machines-map.json'), 'utf8'));
const shift = Date.now() - Date.parse(fx.anchor);
const move = (v) => (typeof v === 'string' && /^\d{4}-\d\d-\d\dT[\d:.]+Z$/.test(v) ? new Date(Date.parse(v) + shift).toISOString() : Array.isArray(v) ? v.map(move) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, move(x)])) : v);
let calls = 0;
const mapReader = async () => {
  calls += 1;
  if (args.includes('--404')) throw new MetoriteError('notyet');
  return args.includes('--empty') ? { map: {}, machines: {} } : move({ map: fx.map, machines: fx.machines });
};
const addon = { id: 'accounts', title: 'Accounts', tab: '/tab', routes: { 'GET /tab': () => ({ body: '<p style="font-family:sans-serif">The private Accounts tab.</p>' }) },
  account: async () => ({ name: 'alice@example.com', plan: 'Max 20x', usage: { weekly: { percent: 56, resetsAt: new Date(Date.now() + 6 * 86400000).toISOString() } } }) };
const s = await startScreen({ port, addons: [addon], mapReader });
console.log(`Open: http://127.0.0.1:${s.port}/?c=${s.newCode()}`);
console.log('A new link (the code works one time): run this script again, or use the same call in a test.');
const stop = async () => { await s.close(); sb.cleanup(); process.exit(0); };
process.on('SIGINT', stop); process.on('SIGTERM', stop);
