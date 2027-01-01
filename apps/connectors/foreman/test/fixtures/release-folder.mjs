// For `tests/unit/test_foreman_update_door.py`. `place <folder>` puts a release of HEAD there, signed with a key that ends
// with this process, and it prints the public key. `check <folder> <key>` reads what the door gave, as a machine does.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SERVED, buildRelease, checkRelease, placeRelease, readProgram, signRelease } from '../../../../../scripts/foreman_release.mjs';
import { fakeApp, throwaway } from '../release-helpers.mjs';

const [what, dir, key] = process.argv.slice(2);
if (what === 'place') {
  const repo = fileURLToPath(new URL('../../../../..', import.meta.url));
  const commit = execFileSync('git', ['-C', repo, 'rev-parse', 'HEAD'], { encoding: 'utf8', windowsHide: true }).trim();
  const k = throwaway();
  placeRelease(signRelease(buildRelease({ repo, commit, app: fakeApp(readProgram(repo, commit).version) }), k.secret), dir, [k.hex]);
  console.log(k.hex);
} else {
  const got = Object.fromEntries(SERVED.map(([part, name]) => [part, fs.readFileSync(path.join(dir, name))]));
  checkRelease({ ...got, version: JSON.parse(got.manifest).version }, [key]);
  console.log('good');
}
