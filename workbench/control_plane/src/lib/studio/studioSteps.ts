/**
 * studioSteps — the member words and the detail of each AI Studio tool step.
 *
 * The trail used to say "Used studio patch" and "Used studio save". The owner
 * asked for what Claude Code and Copilot show: the file that was written, the
 * lines, the check and its result (2026-12-07). `toolSteps.ts` calls this
 * module for a `studio_*` tool, and it stays the ONE place where a tool name
 * becomes a sentence.
 *
 * It only re-words data that the stream already carries. The ARGUMENTS come
 * whole (`tool_args`), so the code of a file write is read from them. The
 * RESULT is a JSON text that the stream can cut at 2,000 characters, so it is
 * read with a tolerant parser and never trusted to be whole. No id and no raw
 * tool name reaches the member: a `package_id` is never shown.
 *
 * Pure of React. Fence: `studioSteps.test.ts`.
 */

import type { StepKind, StepStatus } from "@/lib/toolSteps";
import { withoutFrame } from "@/lib/readout";

/** One file of a code save, for the row and the code block. */
export interface StudioFileChange {
  path: string;
  op: "write" | "patch" | "delete";
  /** Lines that the change adds. Null when the call does not say. */
  added: number | null;
  /** Lines that the change removes. Null when the call does not say. */
  removed: number | null;
  /** The new code of a write, as lines. Empty for a patch or a delete. */
  code: string[];
  /** A patch: the lines that it takes out, and the lines that it puts in. */
  find: string[];
  replace: string[];
}

/** The terminal box of a check of the screens. */
export interface StudioCheckView {
  /** The lines under `$ check`. */
  lines: string[];
  /** ok: each screen compiles. errors: the lines are problems. unchecked: no result yet. */
  state: "ok" | "errors" | "unchecked";
}

/** What the Studio words add to a step. `toolSteps.ts` merges them in. */
export interface StudioStep {
  kind: StepKind;
  label: string;
  status?: StepStatus;
  target?: string;
  files?: StudioFileChange[];
  check?: StudioCheckView;
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/** "a" for one, "b" for the rest: `plural(2, "page")` gives "2 pages". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** The result of a tool as an object, or null when the text is cut or is no JSON. */
export function resultObject(result: string | undefined): Record<string, unknown> | null {
  const text = (result ?? "").trim();
  if (!text.startsWith("{")) return null;
  try {
    const raw: unknown = JSON.parse(text);
    return isObject(raw) ? raw : null;
  } catch {
    return null;
  }
}

/**
 * The head of the result of a render, when the stream cut it (`studio_tools._rendered`). The keys
 * have ONE order, in JSON or in a Python repr. The match starts at the first character, and no text
 * of a person comes before its end. So no text of a record or of a file name can name a file.
 */
const RENDER_HEAD = new RegExp(
  `^\\{\\s*` + ([
    ["ok", "(?:true|True)"], ["errors", "\\[\\]"], ["diff", "\\[\\]"], ["saved", "(?:true|True)"], ["status", "200"],
    ["request_id", "Q([0-9a-f-]{36})Q"], ["package_id", "Q([0-9a-f-]{36})Q"], ["object", "Q([a-z][a-z0-9_]{0,47})Q"],
    ["record_id", "Q([0-9a-f-]{36})Q"], ["file_id", "Q([0-9a-f-]{36})Q"], ["size_bytes", "([0-9]+)"],
  ] as const).map(([k, v]) => `["']${k}["']:\\s*${v.replaceAll("Q", `["']`)}`).join(",\\s*") + "[,}]",
);

/** The keys of a render that saved its file (BRAIN-3), or null for each other result. */
export function renderedResult(result: string | undefined): Record<string, unknown> | null {
  const obj = resultObject(result);
  if (obj) return obj.ok === true && obj.saved === true && typeof obj.file_id === "string" ? obj : null;
  const m = RENDER_HEAD.exec((result ?? "").trim());
  return m && { package_id: m[2], object: m[3], record_id: m[4], file_id: m[5], size_bytes: Number(m[6]) };
}

/**
 * The head of an ask result when the JSON does not parse, for example after
 * the stream cut a long result. The keys of `studio_tools._result` and
 * `_asked` come first, in this order, in JSON or in a Python repr. The match
 * starts at the first character, so text later in a result never makes one.
 */
const ASKED_HEAD =
  /^\{\s*["']ok["']:\s*(?:false|False),\s*["']errors["']:\s*\[\],\s*["']diff["']:\s*\[\],\s*["']saved["']:\s*(?:false|False),\s*["']status["']:\s*202,\s*["']state["']:\s*["'](awaiting|approved)["'],\s*["']request_id["']:\s*["']([0-9a-f-]{36})["']/;

/** A write that asked and saved nothing: a 202 with an open request. Null for each other result. */
export function askedResult(result: string | undefined): { state: "awaiting" | "approved"; requestId: unknown } | null {
  const obj = resultObject(result);
  if (obj) {
    return obj.ok === false && obj.saved === false && obj.status === 202 && (obj.state === "awaiting" || obj.state === "approved")
      ? { state: obj.state, requestId: obj.request_id } : null;
  }
  const m = ASKED_HEAD.exec((result ?? "").trim());
  return m && { state: m[1] as "awaiting" | "approved", requestId: m[2] };
}

/** The `ok` flag of a result, read from a cut text too. Null when it says nothing. */
export function resultOk(result: string | undefined): boolean | null {
  const obj = resultObject(result);
  if (obj && typeof obj.ok === "boolean") return obj.ok;
  const m = /["']ok["']\s*:\s*(true|false)/i.exec((result ?? "").slice(0, 400));
  return m ? m[1].toLowerCase() === "true" : null;
}

/** A word key of a result (`decision`, `check`), read from a cut text too. */
export function resultWord(result: string | undefined, key: string): string | null {
  const obj = resultObject(result);
  if (obj && typeof obj[key] === "string") return obj[key] as string;
  const m = new RegExp(`["']${key}["']\\s*:\\s*["']([a-z_]+)["']`, "i").exec(result ?? "");
  return m ? m[1] : null;
}

/** A string key of a cut result: the text up to the cut, with its escapes read. */
export function resultText(result: string | undefined, key: string): string | null {
  const obj = resultObject(result);
  if (obj && typeof obj[key] === "string") return obj[key] as string;
  const m = new RegExp(`"${key}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)`).exec(result ?? "");
  if (!m) return null;
  let body = m[1];
  // A cut can end in the middle of an escape. Drop a lone backslash.
  if (/(^|[^\\])(\\\\)*\\$/.test(body)) body = body.slice(0, -1);
  try {
    return JSON.parse(`"${body}"`) as string;
  } catch {
    return body.replace(/\\n/g, "\n").replace(/\\"/g, '"').replace(/\\\\/g, "\\");
  }
}

/** The value as an object or list, when it is one or a JSON text of one. */
function parsed(v: unknown): unknown {
  if (typeof v !== "string") return v;
  try {
    return JSON.parse(v) as unknown;
  } catch {
    return null;
  }
}

const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null);

/** The count of lines of a text. An empty text has none, and a last line break adds none. */
export function lineCount(text: string): number {
  return text === "" ? 0 : text.replace(/\r?\n$/, "").split(/\r?\n/).length;
}

const linesOf = (text: string): string[] => (text === "" ? [] : text.replace(/\r?\n$/, "").split(/\r?\n/));

/** `screens/calculator/index.tsx` gives `index.tsx`. */
function baseName(path: string): string {
  return path.split("/").filter(Boolean).pop() ?? path;
}

/**
 * The `changed` rows of a save result, also from a result that the stream cut. The stream keeps
 * 2,000 characters, and the rows come before the long `diff`, so a cut text still holds them whole.
 * Null when the text holds no whole list. STU-CHAT (task 5842): the coding trail reads it.
 */
export function changedRows(result: string | undefined): Record<string, unknown>[] | null {
  const whole = resultObject(result)?.changed;
  if (Array.isArray(whole)) return whole.filter(isObject);
  // A path holds no bracket (`screenCompile` PATH_RE), so the first `]` ends the list.
  const m = /"changed"\s*:\s*(\[[^\]]*\])/.exec(result ?? "");
  if (!m) return null;
  try {
    const rows: unknown = JSON.parse(m[1]);
    return Array.isArray(rows) ? rows.filter(isObject) : null;
  } catch {
    return null;
  }
}

/**
 * The changes of a code save, from its arguments. `cutResult` reads the rows of a cut result too
 * ({@link changedRows}). Main's trail leaves it off, so its words do not change.
 */
export function fileChanges(args: Record<string, unknown> | undefined, result?: string, cutResult = false): StudioFileChange[] {
  const raw = parsed(args?.changes);
  if (!Array.isArray(raw)) return [];
  const rows = cutResult ? changedRows(result) : resultObject(result)?.changed;
  const known = new Map<string, { before: number | null; after: number | null }>();
  if (Array.isArray(rows)) {
    for (const r of rows) {
      if (!isObject(r) || typeof r.path !== "string") continue;
      known.set(r.path, {
        before: typeof r.lines_before === "number" ? r.lines_before : null,
        after: typeof r.lines_after === "number" ? r.lines_after : null,
      });
    }
  }
  const out: StudioFileChange[] = [];
  for (const item of raw) {
    if (!isObject(item)) continue;
    const path = str(item.path);
    const op = item.op === "write" || item.op === "patch" || item.op === "delete" ? item.op : null;
    if (!path || !op) continue;
    const row = known.get(path);
    if (op === "write") {
      const text = typeof item.text === "string" ? item.text : "";
      const code = linesOf(text);
      // A path that the result lists with no earlier text is a new file.
      const removed = row ? (row.before ?? 0) : null;
      out.push({ path, op, added: code.length, removed, code, find: [], replace: [] });
    } else if (op === "patch") {
      const find = linesOf(typeof item.find === "string" ? item.find : "");
      const replace = linesOf(typeof item.replace === "string" ? item.replace : "");
      out.push({ path, op, added: replace.length, removed: find.length, code: [], find, replace });
    } else {
      out.push({ path, op, added: 0, removed: row?.before ?? null, code: [], find: [], replace: [] });
    }
  }
  return out;
}

/** "+112 −0", or "+112" when the removed count is not known. */
export function countsOf(files: readonly StudioFileChange[]): string {
  const added = files.reduce((n, f) => n + (f.added ?? 0), 0);
  const known = files.every((f) => f.removed !== null);
  const removed = files.reduce((n, f) => n + (f.removed ?? 0), 0);
  return known ? `+${added} −${removed}` : `+${added}`;
}

/** Past-tense first word to the plain verb: "Read a file" gives "read a file". */
const BASE_VERB: Record<string, string> = {
  Read: "read", Checked: "check", Updated: "update", Made: "make", Planned: "plan", Showed: "show",
  Looked: "look", Drafted: "draft", Saved: "save", Wrote: "write", Edited: "edit", Changed: "change",
  Deleted: "delete", Paused: "pause", Turned: "turn", Created: "create", Added: "add", Ran: "run", Listed: "list", Asked: "ask",
  Restored: "restore", Shared: "share", Took: "take", Gave: "give", Completed: "complete", Started: "start", Set: "set", Undid: "undo", Built: "build",
};

/** The words that a step reads with after "Could not" and "Did not", for a tool whose done label reads wrong. */
const ACT_WORDS: Record<string, string> = {
  studio_publish: "publish the app",
  studio_delete_package: "delete the app",
  studio_record_delete: "delete the record",
  studio_image_delete: "remove a graphic of the app",
  studio_workflow_publish: "publish the workflow",
};

/** What a done label did, without the verb and the detail: "Deleted an app · +1" gives "an app". */
function actOf(label: string, bare: string): string | null {
  if (ACT_WORDS[bare]) return ACT_WORDS[bare];
  const head = label.split(/ [·:] /)[0].trim();
  const [first, ...rest] = head.split(" ");
  const verb = first === "Looked" && rest[0] === "up" ? "look up" : BASE_VERB[first];
  if (!verb) return null;
  const tail = first === "Looked" && rest[0] === "up" ? rest.slice(1) : rest;
  return [verb, ...tail].join(" ");
}

/** "Could not delete an app": a step that the server refused or that failed. */
export function couldNotLabel(doneLabel: string, bare: string): string {
  const act = actOf(doneLabel, bare);
  return act ? `Could not ${act}` : "Could not finish this step";
}

/** "Did not delete an app": a step that the member stopped, or that no card asked. */
export function didNotLabel(doneLabel: string, bare: string): string {
  const act = actOf(doneLabel, bare);
  return act ? `Did not ${act}` : "Did not make this change";
}

/**
 * "Asked for approval to update a record": a write that opened a card (BRAIN-F1). It is not a failure.
 * The step stays in the chat after the member decides, so the words are true before and after.
 */
export function askedLabel(doneLabel: string, bare: string, state: "awaiting" | "approved"): string {
  const act = actOf(doneLabel, bare) ?? "make this change";
  return state === "awaiting" ? `Asked for approval to ${act}` : `Got approval to ${act}`;
}

/** Did the member stop the act, or did no card ask? A decision other than "approved" says so. */
export function notApproved(result: string | undefined): boolean {
  const decision = resultWord(result, "decision");
  return !!decision && decision !== "approved";
}

/**
 * True when a read gave the rules of the app and no record (`rules_first` of
 * `studio_record_list`, task 6984). The key stands before the text of the rules, so a cut
 * result holds it too, and only our own keys and sentence come before it.
 */
export function rulesFirst(result: string | undefined): boolean {
  const obj = resultObject(result);
  if (obj) return obj.ok === false && obj.rules_first === true;
  const head = (result ?? "").split(/["']app_rules["']/, 1)[0];
  return resultOk(head) === false && /["']rules_first["']\s*:\s*true\b/i.test(head);
}

/** Did the call fail? A wire error, a refusal text or an `ok: false` all say so. */
export function callFailed(result: string | undefined, status: StepStatus): boolean {
  return status === "failed" || resultOk(result) === false;
}

/** The reason of a refusal, in one short text: its `error`, `message`, `reason` or first line. */
export function reasonOf(result: string | undefined): string | null {
  for (const key of ["note", "error", "message", "reason", "detail"]) {
    const t = resultText(result, key);
    if (t && t.trim()) return t.trim().slice(0, 300);
  }
  const errors = resultObject(result)?.errors;
  if (Array.isArray(errors) && errors.length > 0) {
    const e = errors[0];
    const t = isObject(e) ? (str(e.message) ?? str(e.error)) : str(e);
    if (t) return t.slice(0, 300);
  }
  const text = (result ?? "").trim();
  if (text && !text.startsWith("{")) return (text.split(/\r?\n/, 1)[0] ?? "").slice(0, 300) || null;
  return null;
}

function saveStep(args: Record<string, unknown>, result: string | undefined, status: StepStatus): StudioStep {
  const running = status === "running";
  const files = fileChanges(args, running ? undefined : result);
  const decision = resultWord(result, "decision");
  if (!running && decision && decision !== "approved") {
    return { kind: "other", label: "Did not save the file changes", status: "done" };
  }
  if (!running && callFailed(result, status)) {
    // The code is never drawn as written. The detail shows the refusal.
    const asked = fileChanges(args);
    const what = asked.length === 1 ? baseName(asked[0].path) : asked.length > 1 ? plural(asked.length, "file") : "the file changes";
    return { kind: "other", label: `Could not save ${what}`, status: "failed" };
  }
  if (files.length === 0) {
    return { kind: "edit", label: running ? "Writing the files" : "Saved the files", status };
  }
  const counts = countsOf(files);
  if (files.length === 1) {
    const f = files[0];
    const verb = f.op === "delete" ? ["Deleting", "Deleted"]
      : f.op === "patch" ? ["Editing", "Edited"]
      : f.removed ? ["Rewriting", "Rewrote"] : ["Writing", "Wrote"];
    return {
      kind: "edit",
      label: `${verb[running ? 0 : 1]} ${baseName(f.path)} · ${counts}`,
      target: f.path,
      files,
    };
  }
  return {
    kind: "edit",
    label: `${running ? "Changing" : "Changed"} ${files.length} files · ${counts}`,
    files,
  };
}

function checkStep(result: string | undefined, status: StepStatus): StudioStep {
  if (status === "running") {
    return { kind: "run", label: "Checking the screens", check: { lines: [], state: "unchecked" } };
  }
  const word = resultWord(result, "check");
  if (word !== "ok" && word !== "errors" && callFailed(result, status) && !(word === "unchecked" && resultText(result, "note"))) {
    // A refused check (a bad id, a 403) says why. It never says to open Studio.
    return {
      kind: "run",
      label: "Could not check the screens",
      status: "failed",
      check: { lines: [reasonOf(result) ?? "The check was refused"], state: "unchecked" },
    };
  }
  if (word === "ok") {
    return {
      kind: "run",
      label: "Checked the screens: no errors",
      check: { lines: ["compiled, no errors"], state: "ok" },
    };
  }
  if (word === "errors") {
    const text = resultText(result, "lines");
    const lines = text ? withoutFrame(text).split(/\r?\n/).map((l) => l.trim()).filter(Boolean) : [];
    const problems = lines.filter((l) => !/^and \d+ more lines?$/.test(l)).length;
    return {
      kind: "run",
      label: problems > 0 ? `Checked the screens: ${plural(problems, "problem")}` : "Checked the screens: problems found",
      check: { lines, state: "errors" },
    };
  }
  const note = resultText(result, "note");
  return {
    kind: "run",
    label: "Could not check the screens yet",
    check: { lines: note ? [note] : ["Open the app in Studio to check the screens"], state: "unchecked" },
  };
}

/** `estimate_items` gives "Estimate items". A name with a space or a capital stays as written. */
function plainName(name: string): string {
  if (/[\sA-Z]/.test(name)) return name;
  const words = name.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : name;
}

/** The parts of an app manifest, in words: "Estimate (10 fields), 2 pages". */
export function appSummary(raw: unknown): string | null {
  const manifest = parsed(raw);
  if (!isObject(manifest)) return null;
  const parts: string[] = [];
  const objects = Array.isArray(manifest.objects) ? manifest.objects.filter(isObject) : [];
  if (objects.length === 1) {
    const only = objects[0];
    const fields = Array.isArray(only.fields) ? only.fields.length : 0;
    const name = str(only.name) ?? str(manifest.name);
    if (name) parts.push(`${plainName(name)} (${plural(fields, "field")})`);
  } else if (objects.length > 1) {
    const fields = objects.reduce((n, o) => n + (Array.isArray(o.fields) ? o.fields.length : 0), 0);
    parts.push(`${plural(objects.length, "table")} (${plural(fields, "field")})`);
  }
  const pages = Array.isArray(manifest.pages) ? manifest.pages.length : 0;
  if (pages > 0) parts.push(plural(pages, "page"));
  if (parts.length === 0) {
    const name = str(manifest.name);
    return name ? plainName(name) : null;
  }
  return parts.join(", ");
}

/** The manifest that a save, a patch or a draft names: its arguments, else its result. */
function manifestOf(args: Record<string, unknown>, result: string | undefined): unknown {
  if (args.manifest !== undefined) return args.manifest;
  return resultObject(result)?.manifest;
}

/** The check tools: for them `ok: false` means the check ran and found problems. */
const CHECK_TOOLS: Record<string, { object: string; kind: StepKind }> = {
  studio_validate: { object: "the app", kind: "think" },
  studio_patch: { object: "the changes", kind: "think" },
  studio_check_look: { object: "how the app looks", kind: "run" },
};

/** Does the result have the shape of a finished check (a list of problems, or a look verdict)? */
function checkShape(bare: string, result: string | undefined): boolean {
  // A refusal of the look check also holds `errors`. Only a finished look check has a `look` verdict.
  if (bare === "studio_check_look") {
    const o = resultObject(result);
    return o ? typeof o.look === "string" : /["']look["']\s*:/.test(result ?? "");
  }
  const obj = resultObject(result);
  if (obj) return Array.isArray(obj.errors) || Array.isArray(obj.failed) || typeof obj.look === "string";
  return /["']errors["']\s*:\s*\[/.test(result ?? "") || /["']look["']\s*:/.test(result ?? "");
}

/** How many problems a finished check found. Null when a cut result does not say. */
function problemCount(result: string | undefined): number | null {
  const obj = resultObject(result);
  if (!obj) return null;
  const list = Array.isArray(obj.errors) && obj.errors.length > 0 ? obj.errors
    : Array.isArray(obj.failed) ? obj.failed : obj.errors;
  return Array.isArray(list) ? list.length : null;
}

/** A check tool: a check that found problems is done. Only a refusal or a tool error is failed. */
function checkToolStep(bare: string, result: string | undefined, status: StepStatus): StudioStep {
  const { object, kind } = CHECK_TOOLS[bare];
  const running = status === "running";
  if (running) return { kind, label: `Checking ${object}`, status };
  const ran = status !== "failed" && !refusedLike(result) && (resultOk(result) !== false || checkShape(bare, result));
  if (!ran) return { kind, label: `Could not check ${object}`, status: "failed" };
  if (resultOk(result) !== false) return { kind, label: `Checked ${object}`, status };
  if (resultWord(result, "look") === "unchecked") {
    return { kind, label: `Could not check ${object} yet`, status: "done" };
  }
  const n = problemCount(result);
  return { kind, label: n === null || n === 0 ? `Checked ${object}: problems found` : `Checked ${object}: ${plural(n, "problem")}`, status: "done" };
}

const refusedLike = (result: string | undefined): boolean => /^\s*Refused:/.test(result ?? "");

function appStep(bare: string, args: Record<string, unknown>, result: string | undefined, status: StepStatus): StudioStep {
  const running = status === "running";
  // `studio_draft` and `studio_patch` run read-only and store nothing. Only `studio_save` changes the app.
  const summary = appSummary(manifestOf(args, result));
  if (bare === "studio_draft") {
    const lead = running ? "Drafting the app" : "Drafted the app";
    if (!running && callFailed(result, status)) return { kind: "think", label: "Could not draft the app", status: "failed" };
    return { kind: "think", label: summary ? `${lead}: ${summary}` : lead, status };
  }
  const lead = running ? "Updating the app" : "Updated the app";
  if (!running && callFailed(result, status)) return { kind: "edit", label: "The app did not save", status: "failed" };
  return { kind: "edit", label: summary ? `${lead}: ${summary}` : lead, status };
}

/** The `studio_*` steps whose words come from the arguments or the result. */
export function describeStudioStep(
  bare: string,
  args: Record<string, unknown>,
  result: string | undefined,
  status: StepStatus,
): StudioStep | null {
  // A Stop comes first, for every tool: the member stopped it, so it did not run. It is not a failure.
  if (status !== "running" && bare !== "studio_file_save" && bare !== "studio_check_screen" && notApproved(result)) {
    const done = describeOne(bare, args, undefined, "done");
    if (done) return { kind: "other", label: didNotLabel(done.label, bare), status: "done" };
  }
  const step = describeOne(bare, args, result, status);
  const asked = status === "done" ? askedResult(result) : null;
  if (step && asked) return { kind: "other", label: askedLabel(step.label, bare, asked.state), status: "done" };
  if (!step || status === "running" || step.status === "failed") return step;
  // The save and the check read their own result. The check tools read ok: false as problems found.
  if (bare === "studio_file_save" || bare === "studio_check_screen" || bare in CHECK_TOOLS) return step;
  if (callFailed(result, status)) {
    return { kind: step.kind === "read" ? "read" : "other", label: couldNotLabel(step.label, bare), status: "failed" };
  }
  return step;
}

function describeOne(
  bare: string,
  args: Record<string, unknown>,
  result: string | undefined,
  status: StepStatus,
): StudioStep | null {
  const running = status === "running";
  switch (bare) {
    case "studio_file_save":
      return saveStep(args, result, status);
    case "studio_check_screen":
      return checkStep(result, status);
    case "studio_files": {
      const path = str(args.path);
      if (path) return { kind: "read", label: `${running ? "Reading" : "Read"} ${baseName(path)}`, target: path };
      const obj = resultObject(result);
      const count = typeof obj?.count === "number" ? obj.count : null;
      return {
        kind: "read",
        label: running ? "Reading the files" : count !== null ? `Read ${plural(count, "file")}` : "Read the files",
      };
    }
    case "studio_validate":
    case "studio_patch":
    case "studio_check_look":
      return checkToolStep(bare, result, status);
    case "studio_save":
    case "studio_draft":
      return appStep(bare, args, result, status);
    case "studio_interview":
      return { kind: "think", label: running ? "Planning the questions" : "Planned the questions" };
    case "studio_plan":
      return { kind: "think", label: running ? "Showing the plan" : "Showed the plan" };
    case "studio_logo":
      if (!running && callFailed(result, status)) {
        return { kind: "edit", label: "Could not make the app logo", status: "failed" };
      }
      return { kind: "edit", label: running ? "Making the app logo" : "Made the app logo", status };
    case "studio_record_update":
      // BRAIN-3: a resend that made a PDF. Each other call keeps "Updated a record".
      if (!running && renderedResult(result)) return { kind: "edit", label: "Made a PDF" };
      // BRAIN-F1: the ask of a PDF. A refused ask keeps the words of an update.
      if (!running && str(args.pdf_field) && askedResult(result)) return { kind: "edit", label: "Made a PDF" };
      return null;
    case "studio_revisions": {
      // BRAIN-F1: one tool lists and restores. A restore waits on its card while it runs.
      const act = str(args.act)?.toLowerCase();
      if (act === "revert") {
        const n = /^[0-9]{1,10}$/.exec(String(args.revision ?? "").trim())?.[0];
        const what = n && Number(n) > 0 ? `version ${Number(n)} of the app` : "a version of the app";
        return { kind: "edit", label: `${running ? "Restoring" : "Restored"} ${what}` };
      }
      return { kind: "read", label: `${running ? "Listing" : "Listed"} the versions of the app` };
    }
    case "studio_backups": {
      // STU-MCP S5: one tool lists, makes, restores, deletes and reads. A restore waits on its card while it runs.
      const act = str(args.act)?.trim().toLowerCase();
      if (act === "restore") {
        // After 90 seconds the tool answers that the job still runs.
        const still = running || resultWord(result, "state") === "running";
        return { kind: "edit", label: still ? "Restoring a backup of the app" : "Restored a backup of the app" };
      }
      if (act === "make") {
        const still = running || resultWord(result, "state") === "running";
        return { kind: "edit", label: still ? "Making a backup of the app" : "Made a backup of the app" };
      }
      if (act === "delete") return { kind: "edit", label: running ? "Deleting a backup of the app" : "Deleted a backup of the app" };
      if (act === "prepared") return { kind: "read", label: `${running ? "Reading" : "Read"} the version that waits` };
      return { kind: "read", label: `${running ? "Listing" : "Listed"} the backups of the app` };
    }
    case "studio_app_people": {
      // SHARE-3a-3b: one tool lists, shares and unshares. A share waits on its card while it runs.
      const act = str(args.act)?.trim().toLowerCase();
      if (act === "share") {
        return { kind: "edit", label: running ? "Sharing the app with people" : "Shared the app with people" };
      }
      if (act === "unshare") {
        return { kind: "edit", label: running ? "Taking back a share of the app" : "Took back a share of the app" };
      }
      // SHARE-1c-3b: the roles of the people in the app.
      if (act === "give_role") {
        return { kind: "edit", label: running ? "Giving a role in the app" : "Gave a role in the app" };
      }
      if (act === "take_role") {
        return { kind: "edit", label: running ? "Taking away a role in the app" : "Took away a role in the app" };
      }
      if (act === "roles") return { kind: "read", label: `${running ? "Reading" : "Read"} the roles in the app` };
      return { kind: "read", label: `${running ? "Listing" : "Listed"} who can use the app` };
    }
    case "studio_code_writers": {
      // J7-CHAT: one tool reads and changes who can write code. A change waits on its card while it runs.
      const act = str(args.act)?.trim().toLowerCase();
      if (act === "pause") return { kind: "edit", label: running ? "Pausing code" : "Paused code" };
      if (act === "resume") return { kind: "edit", label: running ? "Turning code on again" : "Turned code on again" };
      if (act && act !== "list") {
        return { kind: "edit", label: running ? "Changing who can write code" : "Changed who can write code" };
      }
      return { kind: "read", label: `${running ? "Reading" : "Read"} who can write code` };
    }
    case "studio_install_package": {
      // BRAIN-4c: the answer of a member that an install names. Each other act installs the app.
      const act = str(args.act)?.trim().toLowerCase();
      if (act === "consent") {
        return { kind: "edit", label: running ? "Asking for your consent" : "Saved your consent for the app" };
      }
      if (act === "withdraw") {
        return { kind: "edit", label: running ? "Asking you to confirm your no" : "Saved your answer · the app does not run as you" };
      }
      return null;
    }
    case "studio_image":
      if (!running && callFailed(result, status)) {
        return { kind: "edit", label: "Could not make a graphic of the app", status: "failed" };
      }
      return { kind: "edit", label: running ? "Making a graphic of the app" : "Made a graphic of the app", status };
    case "studio_image_delete":
      if (!running && callFailed(result, status)) {
        return { kind: "edit", label: "Could not remove a graphic of the app", status: "failed" };
      }
      return { kind: "edit", label: running ? "Removing a graphic of the app" : "Removed a graphic of the app", status };
    case "studio_view_manage": {
      // `op: list` only reads. Any other op changes a view.
      if (str(args.op)?.toLowerCase() === "list") {
        return { kind: "read", label: running ? "Reading the views of the app" : "Read the views of the app" };
      }
      return { kind: "edit", label: running ? "Changing a view of the app" : "Changed a view of the app" };
    }
    case "studio_describe":
    case "studio_list_actions":
      return { kind: "read", label: running ? "Looking up the Studio parts" : "Looked up the Studio parts" };
    default:
      return null;
  }
}

/** True for a tool of the Studio packs. The trail keeps itself open for them while a build runs. */
export function isStudioTool(bare: string): boolean {
  return bare.startsWith("studio_");
}
