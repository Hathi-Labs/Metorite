// The part that both installers share (FORGE-8b, metorite_forge.md §14.2). `foremanInstallBuild.mjs` puts it
// into install.sh and install.ps1, between single quotes, and it is one argument of node there.
// So it holds no single quote, no double quote and no backslash: Windows PowerShell 5.1 breaks an argument
// with a double quote. The build stops when one is here.
//
// It downloads the program, checks its sha256, and only then writes and runs a part of it. It reads no token.
const [url, sha256] = process.argv.slice(1);
const { createHash } = await import(`node:crypto`);
const { pathToFileURL } = await import(`node:url`);
const fs = await import(`node:fs`);
const os = await import(`node:os`);
const path = await import(`node:path`);
const stop = (text) => { console.error(text); process.exit(1); };

const bytes = await fetch(url, { redirect: `error`, signal: AbortSignal.timeout(120000) })
  .then(async (r) => (r.ok ? Buffer.from(await r.arrayBuffer()) : null)).catch(() => null);
if (!bytes) stop(`The download of Metorite Foreman failed, so nothing was installed. Check the network, then run the command again.`);
if (createHash(`sha256`).update(bytes).digest(`hex`) !== sha256) stop(`The downloaded file is not the one that this command expects, so nothing was installed. Run the command again.`);

const dir = fs.mkdtempSync(path.join(os.tmpdir(), `metorite-foreman-`));
try {
  for (const [name, text] of Object.entries(JSON.parse(bytes.toString(`utf8`)).files)) {
    const file = path.join(dir, name);
    fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
    fs.writeFileSync(file, text, { mode: 0o600 });
  }
  const { install } = await import(pathToFileURL(path.join(dir, `src`, `setup.mjs`)).href);
  await install({ from: dir });
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
} finally {
  fs.rmSync(dir, { recursive: true, force: true });
}
