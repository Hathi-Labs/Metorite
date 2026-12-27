#!/usr/bin/env node
/**
 * The type check of the workbench, in parts (task 6684).
 *
 * `tsc --noEmit` needed 4.4 GB on 2026-12-23, and it grew by about 49 MB a day.
 * It keeps each type that it finds until the end. This script makes the same
 * program from the same tsconfig.json, checks a part of the files, throws the
 * checker away and goes on with a new one. The files are read once. So the
 * memory is the program plus the largest part, and not the program plus all.
 *
 * Measured on 2026-12-23: 2.9 GB of process memory and 176 s, where tsc took
 * 4.4 GB and 122 s. The program alone is 1.9 GB, and it still grows with
 * the code.
 *
 * Each part sees the WHOLE program, so a file gets the same errors as with tsc.
 * One known exception: a circular type (for example a `ReturnType` that reads
 * itself) that crosses two parts. TypeScript gives such a type the value `any` at
 * the place where the check enters the circle, so the order of the check decides
 * what it reports. A full `npx tsc --noEmit` usually shows it.
 * Exit codes: 0 no error, 2 a type error, as tsc.
 *
 * Usage: node scripts/typecheck.mjs [tsconfig.json] [--part-nodes=N] [--warn-mb=N]
 * The test uses the two options.
 */
import path from "node:path";
import v8 from "node:v8";
import vm from "node:vm";
import { createRequire } from "node:module";

const ts = createRequire(path.join(process.cwd(), "package.json"))("typescript");

const option = (name) => Number(process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=")[1]);

/** The syntax nodes of one part. Lower it for less memory and more time. */
const PART_NODES = option("part-nodes") || 900_000;
/** Warn when the memory passes this share of the heap limit. */
const WARN_SHARE = 0.8;

v8.setFlagsFromString("--expose-gc");
const gc = vm.runInNewContext("gc");
const heapMb = () => Math.round(process.memoryUsage().heapUsed / 1024 / 1024);

function main() {
  const configPath = path.resolve(process.argv.slice(2).find((a) => !a.startsWith("--")) || "tsconfig.json");
  const config = ts.getParsedCommandLineOfConfigFile(
    configPath,
    { noEmit: true, incremental: false },
    { ...ts.sys, onUnRecoverableConfigFileDiagnostic: (d) => { throw new Error(ts.flattenDiagnosticMessageText(d.messageText, "\n")); } },
  );
  const host = ts.createCompilerHost(config.options, true);
  const readFile = host.getSourceFile;
  const files = new Map();
  // One object for each file, so the next program does not read it again. It gets
  // no link to the old program, because that link kept the old checker in memory.
  host.getSourceFile = (name, ...rest) => {
    if (!files.has(name)) files.set(name, readFile(name, ...rest));
    return files.get(name);
  };
  const newProgram = () => ts.createProgram({
    rootNames: config.fileNames, options: config.options, host,
    configFileParsingDiagnostics: config.errors, projectReferences: config.projectReferences,
  });

  // tsc also reports declaration errors with these options, and this script does not.
  if (ts.getEmitDeclarations(config.options)) throw new Error("typecheck.mjs does not support `declaration` or `composite`");

  let program = newProgram();
  const parts = [[]];
  let nodes = 0;
  for (const f of program.getSourceFiles()) {
    // TypeScript decides which files it skips (`skipLibCheck`), and a skipped file
    // costs nothing. So each file is in a part, a `.ts` file of a package too.
    const weight = f.isDeclarationFile ? 0 : f.nodeCount;
    if (nodes + weight > PART_NODES && nodes > 0) { parts.push([]); nodes = 0; }
    parts.at(-1).push(f.fileName);
    nodes += weight;
  }

  const found = [...program.getConfigFileParsingDiagnostics(), ...program.getOptionsDiagnostics(), ...program.getSyntacticDiagnostics()];
  let peak = 0;
  let checked = 0;
  parts.forEach((part, i) => {
    if (i > 0) { program = null; gc(); program = newProgram(); }
    for (const name of part) { found.push(...program.getSemanticDiagnostics(program.getSourceFile(name))); if (!program.getSourceFile(name).isDeclarationFile) checked += 1; }
    found.push(...program.getGlobalDiagnostics());
    gc();
    peak = Math.max(peak, heapMb());
    console.log(`typecheck: part ${i + 1} of ${parts.length}, ${part.length} files, ${heapMb()} MB, ${Math.round(process.uptime())} s`);
  });

  const errors = ts.sortAndDeduplicateDiagnostics(found).filter((d) => d.category === ts.DiagnosticCategory.Error);
  if (errors.length) {
    console.log(ts.formatDiagnostics(errors, { getCurrentDirectory: () => process.cwd(), getCanonicalFileName: (f) => f, getNewLine: () => "\n" }));
  }
  if (!errors.length && !checked) throw new Error("typecheck.mjs found no file to check");
  const limit = Math.round(v8.getHeapStatistics().heap_size_limit / 1024 / 1024);
  console.log(`typecheck: ${errors.length} errors, ${checked} source files, peak ${peak} MB of ${limit} MB, ${Math.round(process.uptime())} s`);
  if (peak > (option("warn-mb") || limit * WARN_SHARE)) {
    console.log(`::warning title=The type check is near its memory limit::It keeps ${peak} MB of ${limit} MB. Lower PART_NODES in scripts/typecheck.mjs, or find what grew (task 6684).`);
  }
  return errors.length ? 2 : 0;
}

process.exitCode = main();
