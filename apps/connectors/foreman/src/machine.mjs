// @ts-check
/**
 * The number of this machine for one organization (FORGE-7a, metorite_forge.md §6.1).
 *
 * The raw number never leaves `rawNumber`, except as the key of the HMAC. No
 * error, log, file or answer holds it. Two organizations get two values for one
 * machine, and each user of one machine gets the same value.
 *
 * The system and the runner are options, as in tree.mjs, so a test can check
 * each system by injection. This file uses no shell and no network.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { uuid } from './watch.mjs';

const NO_NUMBER = 'Foreman could not read the number that this system gives its machine. On Linux, check that /etc/machine-id holds 32 characters. Then run the command again.';
const GUID = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';

/** The raw number in lower case, or null. @param {import('./tree.mjs').Sys} o */
function rawNumber(o) {
  const platform = o.platform ?? process.platform;
  const readFile = o.readFile ?? ((f) => fs.readFileSync(f, 'utf8'));
  const env = o.env ?? process.env;
  /** @param {string} exe @param {string[]} args */
  const ask = (exe, args) => {
    const r = (o.run ?? spawnSync)(exe, args, { encoding: 'utf8', shell: false, windowsHide: true, timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'] });
    return r.status === 0 && !r.error ? String(r.stdout) : '';
  };
  let found = null;
  if (platform === 'win32') {
    const reg = path.win32.join(env.SystemRoot || 'C:\\Windows', 'System32', 'reg.exe');
    found = new RegExp(`MachineGuid\\s+REG_SZ\\s+(${GUID})\\s*$`, 'im').exec(ask(reg, ['query', 'HKLM\\SOFTWARE\\Microsoft\\Cryptography', '/v', 'MachineGuid', '/reg:64']));
  } else if (platform === 'darwin') {
    found = new RegExp(`"IOPlatformUUID"\\s*=\\s*"(${GUID})"`, 'i').exec(ask('/usr/sbin/ioreg', ['-rd1', '-c', 'IOPlatformExpertDevice']));
  } else {
    for (const file of ['/etc/machine-id', '/var/lib/dbus/machine-id']) {
      try { found = /^([0-9a-f]{32})$/i.exec(readFile(file).trim()); } catch { /* not there */ }
      if (found) break;
    }
  }
  const n = found ? found[1].toLowerCase() : null;
  return n && !/^[0-]+$/.test(n) ? n : null;
}

/**
 * 32 hex characters for this machine and this organization.
 * @param {string} organizationId @param {import('./tree.mjs').Sys} [o]
 */
export function machineKey(organizationId, o = {}) {
  const org = uuid(organizationId);
  if (!org) throw new Error('Foreman does not know the organization of this machine. Run: foreman connect');
  let raw = null;
  try { raw = rawNumber(o); } catch { /* the error can hold the output, so it goes no further */ }
  if (!raw) throw new Error(NO_NUMBER);
  return crypto.createHmac('sha256', raw).update(`foreman-machine-v1:${org}`).digest('hex').slice(0, 32);
}
