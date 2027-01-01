// A small Windows program for the tests of the release tool. It holds the parts that the tool reads, and it cannot run.
import crypto from 'node:crypto';

const wide = (t) => Buffer.from(`${t}\0`, 'utf16le');
const text = (key, value) => { const head = Buffer.concat([Buffer.alloc(6), wide(key)]); const pad = Buffer.alloc((4 - (head.length % 4)) % 4); const b = Buffer.concat([head, pad, wide(value)]); return Buffer.concat([b, Buffer.alloc((4 - (b.length % 4)) % 4)]); };

/** The word ProductVersion is also outside the block, as in the real app. */
export function fakeApp(version, { machine = 0x8664, subsystem = 2, blocks = 1 } = {}) {
  const head = Buffer.alloc(256);
  head.write('MZ', 0, 'latin1'); head.writeUInt32LE(64, 0x3c); head.write('PE\0\0', 64, 'latin1');
  head.writeUInt16LE(machine, 68); head.writeUInt16LE(subsystem, 64 + 24 + 68);
  const body = Buffer.concat([Buffer.alloc(6), wide('VS_VERSION_INFO'), Buffer.alloc(2), text('FileVersion', version), text('ProductVersion', version)]);
  body.writeUInt16LE(body.length, 0);
  return Buffer.concat([head, wide('ProductVersion'), wide('9.9.9'), ...Array(blocks).fill(body), Buffer.alloc(3000, 7)]);
}

/** A key that lives in this process only. `hex` is its public half, in the form of `keys.mjs`. */
export const throwaway = () => { const k = crypto.generateKeyPairSync('ed25519'); return { secret: k.privateKey, open: k.publicKey, hex: k.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('hex') }; };
