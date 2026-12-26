/**
 * The plain words of the install dialog (STU-UX-1, task 5592), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554, `installWordsFlag.ts`).
 *
 * `plainSummaryOf` says what an app asks in six plain rows. `sectionsOf` gives the detail: every
 * term of the answer in plain words (owner decision 2026-12-23, "Detail in words"). Each field has
 * its type, each action says what it sets, and each rule is a sentence. The detail holds no count,
 * no key and no raw text. With the flag off, the install screen draws the rows of
 * `installConsent.ts`, as before. This module walks the same answer, and holds NO list of
 * capabilities: a new key of the answer is a new section of the detail, in generic words.
 *
 * The words are a pure function of the answer, so the hash binds what the member reads. Each leaf
 * value shows (a lossless read). A name loses its `_`, `.` and camel humps (`nameWords`), and any
 * other text shows as it is. The Python twins are `_plain_rows` and `_words_sections` in
 * `acb_skills/studio_tools.py`. Both fences read `tests/fixtures/install_words_cases.json`.
 *
 * Pure of React. Fence: `installWords.test.ts` and `InstallWords.test.tsx`.
 */
import { providerLabel } from "@/app/integrations/lib/providerLabel";

import { showInvisible } from "./approvalsModel";
import { type ConsentAnswer, type ConsentSection, actionOf, humanKey } from "./installConsent";

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v) && !(v instanceof Num);
const has = (o: object, k: string): boolean => Object.prototype.hasOwnProperty.call(o, k);

/** Headings of the detail, for the keys that the gateway sends today. A key that is not here uses its own name. */
const LABELS: Record<string, string> = {
  reads: "Records it reads",
  writes: "Records it changes",
  links: "Records of other apps it reads",
  app_reads: "Reads from",
  exports: "Other apps can read",
  sends: "What it sends",
  connections: "Accounts it connects to",
  viewers: "Who sees it",
  knowledge: "Knowledge it reads",
  hooks: "Parts it adds to other apps",
  runtime: "Extra code",
  sensitive_fields: "Private fields",
  unclassified: "Other parts",
  shapes: "Rules and layout",
  run_as: "Who it runs as",
};

/** What a section says when the answer holds nothing for it. */
const EMPTY: Record<string, string> = {
  sensitive_fields: "No field of this app is marked private.",
  run_as: "Each person uses it with their own access.",
};
const EMPTY_LINE = "None";

/** The one line of the rules and layout in the plain summary. The detail holds each term. */
export const SHAPES_LINE = "The exact rules, fields and layout are part of what you approve.";

/** The name of a thing of the app in words: "ticket_reply" gives "ticket reply". */
export const humanName = (name: string): string => name.replace(/[_-]+/g, " ").trim();
const sentenceCase = (s: string): string => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

export const labelOf = (key: string): string => (has(LABELS, key) ? LABELS[key] : humanKey(key));
export const emptyLineOf = (key: string): string => (has(EMPTY, key) ? EMPTY[key] : EMPTY_LINE);

function isEmpty(v: unknown): boolean {
  if (v === null || v === undefined || v === "") return true;
  if (Array.isArray(v)) return v.every(isEmpty);
  if (isObject(v)) return Object.values(v).every(isEmpty);
  return false;
}

// ── The detail in words (owner decision 2026-12-23) ────────────────────────

/** The words of an inner key of the answer (`_WORD_KEYS` of the Python twin). */
const KEY_WORDS: Record<string, string> = {
  kind: "Type",
  packages: "Libraries",
  as: "Account",
  name: "Name",
  ops: "Allowed",
  roles: "Roles",
  open: "Open to everyone",
  restricted: "Some roles only",
  access: "Access",
  providers: "Services",
  mcp_servers: "Tool servers",
  needs: "Needs",
  unknown: "Not understood",
  contributes: "Adds",
  extends: "Builds on",
  slots: "Slots",
  overrides: "Replaces",
  integrations: "Sends through",
  mcp_tools: "Tools of other services",
  workflows: "Workflows",
  logic: "Logic",
  door_ops: "Actions of other apps",
  app_workflows: "Its own workflows",
  scopes: "Permissions",
};

/** What each rule kind does (`studio_consent.RULE_REACH`, the words of `widens`). */
const RULE_REACH: Record<string, string> = {
  range: "a guard on the writes",
  unique: "a guard on the writes",
  group_sum_min: "a guard on the writes",
  state_machine: "a guard on the moves of a field",
  formula: "writes a computed field",
  rollup: "reads the lines of another object",
  hierarchy: "a guard on the tree",
  timer: "runs with no member",
  lookup: "reads a row of another object",
};

/** What a filled field holds (`FieldDef.fill`, D22b-1). */
const FILL_WORDS: Record<string, string> = {
  author: "filled with its author",
  created: "filled with the time it was made",
};
/** The order of the words of a field: its type first. */
const FIELD_ORDER = ["type", "to", "lines", "many", "hot", "fill"];

/** A name of the answer: an identifier, or a path of them ("crm.deal"). */
const IDENT = /^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$/;

/** A number of a JSON text of the answer, as its own text: `1.0` stays `1.0`, and no digit drops. */
class Num {
  constructor(readonly text: string) {}
}

const NUMBER = /^(?:-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|-?Infinity|NaN|true|false|null)/;

/**
 * A JSON text of the answer, parsed, with each number as a `Num`. `JSON.parse` turns `1.0` into
 * `1` and cuts a long integer, so this small reader keeps the text of each number, as Python does.
 * A text that is not JSON stays a text, so it still shows (`_wjson` of the Python twin).
 */
export function parsed(text: unknown): unknown {
  if (typeof text !== "string") return text;
  let i = 0;
  const fail = (): never => { throw new SyntaxError("not JSON"); };
  const space = () => { while (i < text.length && " \t\n\r".includes(text[i])) i += 1; };
  const str = (): string => {
    let j = i + 1;
    while (j < text.length && text[j] !== '"') j += text[j] === "\\" ? 2 : 1;
    if (j >= text.length) fail();
    const s = JSON.parse(text.slice(i, j + 1)) as string;
    i = j + 1;
    return s;
  };
  const value = (): unknown => {
    space();
    const c = text[i];
    if (c === "{" || c === "[") {
      i += 1;
      const list: unknown[] = [];
      // A map with no prototype, so a key such as `__proto__` is a key like any other.
      const map = Object.create(null) as Record<string, unknown>;
      const end = c === "{" ? "}" : "]";
      space();
      if (text[i] === end) { i += 1; return c === "{" ? map : list; }
      for (;;) {
        space();
        if (c === "{") {
          if (text[i] !== '"') fail();
          const key = str();
          space();
          if (text[i] !== ":") fail();
          i += 1;
          map[key] = value();
        } else {
          list.push(value());
        }
        space();
        if (text[i] === ",") { i += 1; continue; }
        if (text[i] === end) { i += 1; return c === "{" ? map : list; }
        fail();
      }
    }
    if (c === '"') return str();
    const lit = NUMBER.exec(text.slice(i));
    if (!lit) return fail();
    i += lit[0].length;
    if (lit[0] === "true" || lit[0] === "false") return lit[0] === "true";
    return lit[0] === "null" ? null : new Num(lit[0]);
  };
  try {
    const out = value();
    space();
    return i === text.length ? out : text;
  } catch {
    return text;
  }
}

/** A name in words: "ticket_reply" gives "ticket reply", "crm.deal" "crm deal" and "multiSelect" "multi select". Any other text shows as it is. */
export function nameWords(text: string): string {
  if (!IDENT.test(text)) return text;
  const humps = text.replace(/([a-z0-9])([A-Z])/g, (_m, a: string, b: string) => `${a} ${b.toLowerCase()}`);
  return humps.replace(/[._]+/g, " ").trim() || text;
}

/**
 * An inner key in words, for the middle of a sentence. Only a key of the consent answer itself
 * (`table`) takes the words of `KEY_WORDS`. A key that the author of the app wrote, in a JSON text
 * of the answer, shows by its own name: a field `kind` of an action set must not read as a type,
 * and `open` must not read as a right to see (`_wkey` of the Python twin).
 */
const keyWords = (key: string, table = false): string => {
  if (!table) return nameWords(key);
  const word = has(KEY_WORDS, key) ? KEY_WORDS[key] : nameWords(key);
  return word.charAt(0).toLowerCase() + word.slice(1);
};

const filled = (v: unknown): boolean => (Array.isArray(v) ? v.length > 0 : isObject(v) && Object.keys(v).length > 0);

/**
 * One value in words, whole (`_wval` of the Python twin). `table`: the value is a part of the
 * consent answer itself, so its keys take the words of `KEY_WORDS`.
 */
export function phraseOf(v: unknown, table = false): string {
  if (v === null || v === undefined) return "none";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (v instanceof Num) return v.text;
  if (typeof v === "string") return nameWords(v);
  if (Array.isArray(v)) return v.length > 0 ? joinAnd(v.map((x) => (filled(x) ? `(${phraseOf(x, table)})` : phraseOf(x, table)))) : "none";
  if (isObject(v)) {
    const entries = Object.entries(v);
    return entries.length > 0 ? entries.map(([k, x]) => pair(k, x, table)).join(", ") : "nothing";
  }
  return String(v);
}

/** One key of a map and its value: a map inside goes in brackets (`_wpair` of the Python twin). */
function pair(k: string, x: unknown, table: boolean): string {
  return `${keyWords(k, table)} ${isObject(x) && filled(x) ? `(${phraseOf(x, table)})` : phraseOf(x, table)}`;
}

/** The text as a sentence: a capital first and a full stop last. */
const sentence = (text: string): string => {
  const s = sentenceCase(text);
  return s.endsWith(".") ? s : `${s}.`;
};

/** "ticket" gives "ticket records", and "crm.deal" gives "deal records of the crm app". */
function recordsOf(name: unknown): string {
  if (typeof name !== "string") return `records of ${phraseOf(name)}`;
  if (IDENT.test(name) && name.includes(".")) {
    const at = name.indexOf(".");
    return `${nameWords(name.slice(at + 1))} records of the ${nameWords(name.slice(0, at))} app`;
  }
  return `${nameWords(name)} records`;
}

/** The records of many objects in one phrase: "ticket and ticket reply records". */
function manyRecords(names: unknown[]): string {
  if (names.every((x) => typeof x === "string" && !x.includes("."))) {
    return `${joinAnd(names.map((x) => nameWords(x as string)))} records`;
  }
  return joinAnd(names.map(recordsOf));
}

/** The lines of a value that no table of words knows: one sentence for each item or key. */
function genericLines(v: unknown): string[] {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) return [];
  if (isObject(v) && Object.keys(v).length === 0) return [];
  if (Array.isArray(v)) return v.map((x) => sentence(phraseOf(x, true)));
  if (isObject(v)) return Object.entries(v).map(([k, x]) => sentence(pair(k, x, true)));
  return [sentence(phraseOf(v, true))];
}

/** The keys of a row that no sentence names, in words after a comma, or nothing. `table`: the row is a part of the consent answer itself. */
function rest(row: Record<string, unknown>, known: string[], table = false): string {
  const left = Object.fromEntries(Object.entries(row).filter(([k]) => !known.includes(k)));
  return Object.keys(left).length > 0 ? `, with ${phraseOf(left, table)}` : "";
}

const field = (row: Record<string, unknown>, k: string): unknown => (has(row, k) ? row[k] : null);

/** One sentence for each item of a list, or the generic lines of another value. */
const eachOf = (v: unknown, each: (x: unknown) => string): string[] => (Array.isArray(v) ? v.map(each) : genericLines(v));

/** What a list of operations does, as verbs: get and list give "opens and looks through". */
function doesOf(ops: unknown): string {
  if (!Array.isArray(ops)) return `reaches, with the operations ${phraseOf(ops)},`;
  const verbs = ops.map((o) => (typeof o === "string" && has(OP_VERBS, o) ? OP_VERBS[o] : `runs ${phraseOf(o)} on`));
  return joinAnd(verbs) || "reaches";
}

/** `reads` and `writes`: what the app does to the records of each object. Objects with the same operations share one sentence. */
function opsLines(rows: unknown): string[] {
  if (!Array.isArray(rows)) return genericLines(rows);
  const groups = new Map<string, string[]>();
  const add = (key: string, name?: string) => {
    if (!groups.has(key)) groups.set(key, []);
    if (name !== undefined) groups.get(key)?.push(name);
  };
  for (const row of rows) {
    if (!isObject(row) || !has(row, "object")) add(sentence(phraseOf(row, true)));
    else if (Object.keys(row).length === 2 && has(row, "ops") && typeof row.object === "string") add(doesOf(row.ops), nameWords(row.object));
    else add(sentence(`${doesOf(field(row, "ops"))} ${recordsOf(row.object)}${rest(row, ["object", "ops"], true)}`));
  }
  return [...groups].map(([does, names]) => (names.length > 0 ? sentence(`${does} ${joinAnd(names)} records`) : does));
}

/** `app_reads` (BRAIN-9a): what the app reads of another app. The app is the text of `namedApps`, so it shows as it is. */
const appReadLines = (v: unknown): string[] => eachOf(v, (row) => (isObject(row) && has(row, "object") && typeof row.app === "string"
  ? sentence(`${doesOf(field(row, "ops"))} ${recordsOf(row.object)} of ${row.app}${rest(row, ["app", "object", "ops"], true)}`)
  : sentence(`reads from another app: ${phraseOf(row, true)}`)));

/** BRAIN-9c. The words of an entry with the mark. The owner of the other app reads the copy, and that app can export it. */
export const COPY_HOW = "The owner of such an app can read the copy, and that app can give it to other apps.";

/** What an app sends when it sends nothing itself, and other apps read it. "Nothing leaves this app" is false then. */
const QUIET_BUT_EXPORTS = "Nothing, except what other apps can read.";

/** `exports` (BRAIN-9a): what other apps read of this app, and what they can copy (BRAIN-9c). */
const exportLines = (v: unknown): string[] => eachOf(v, (row) => (isObject(row) && has(row, "object") && has(row, "fields")
  ? sentence(`other apps can read ${row.copy === true ? "and keep a copy of " : ""}${phraseOf(row.fields)} of ${recordsOf(row.object)}${rest(row, row.copy === true ? ["object", "fields", "copy"] : ["object", "fields"], true)}`)
  : sentence(`other apps can read ${phraseOf(row, true)}`)));

function sendsLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const split = (x: string): [string, string] => [x.slice(0, x.indexOf(".")), x.slice(x.indexOf(".") + 1)];
  const each: Record<string, (x: unknown) => string> = {
    integrations: (x) => {
      if (typeof x === "string" && x.includes(".")) {
        const [name, action] = split(x);
        return sentence(`sends through ${connectionName(name)}, with the action ${nameWords(action)}`);
      }
      return sentence(`sends through ${typeof x === "string" ? connectionName(x) : phraseOf(x)}`);
    },
    mcp_tools: (x) => {
      const text = typeof x === "string" ? x.replace(/^mcp:/, "") : "";
      if (text.includes(".")) {
        const [server, tool] = split(text);
        return sentence(`calls the tool ${nameWords(tool)} of the tool server ${nameWords(server)}`);
      }
      return sentence(`calls the tool ${phraseOf(x)}`);
    },
    workflows: (x) => sentence(`starts the workflow ${phraseOf(x)}`),
    logic: (x) => sentence(`runs the logic ${phraseOf(x)}`),
    door_ops: (x) => {
      if (typeof x === "string" && x.includes(".")) {
        const [app, op] = split(x);
        return sentence(`uses the action ${nameWords(op)} of the app ${nameWords(app)}`);
      }
      return sentence(`uses the action ${phraseOf(x)} of another app`);
    },
    unknown: (x) => sentence(`uses an action that this screen cannot describe: ${phraseOf(parsed(x))}`),
    app_workflows: (x) => sentence(`runs a workflow of its own: ${phraseOf(parsed(x))}`),
  };
  return Object.entries(v).flatMap(([k, items]) => (has(each, k) ? eachOf(items, each[k]) : genericLines({ [k]: items })));
}

const accountOf = (a: unknown): string => (a === "member" ? "the own account of each person"
  : a === "org" ? "one shared account" : `the account ${phraseOf(a)}`);

function scopesOf(scopes: unknown): string {
  if (scopes === null || scopes === undefined) return "and it can ask for any permission";
  if (Array.isArray(scopes) && scopes.length === 0) return "and it asks for no permission";
  if (Array.isArray(scopes)) return `with the ${scopes.length === 1 ? "permission" : "permissions"} ${phraseOf(scopes)}`;
  return `with the permissions ${phraseOf(scopes)}`;
}

function needLine(need: unknown): string {
  if (!isObject(need)) return sentence(`needs ${phraseOf(need)}`);
  const name = field(need, "name");
  const shown = typeof name === "string" ? connectionName(name) : phraseOf(name);
  return sentence(`uses ${accountOf(field(need, "as"))} for ${shown}, ${scopesOf(field(need, "scopes"))}${rest(need, ["name", "as", "scopes"], true)}`);
}

function connectionLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  return Object.entries(v).flatMap(([k, items]) => {
    if (k === "providers" && Array.isArray(items)) {
      return items.length > 0
        ? [sentence(`connects to ${joinAnd(items.map((x) => (typeof x === "string" ? connectionName(x) : phraseOf(x))))}`)] : [];
    }
    if (k === "mcp_servers") {
      return eachOf(items, (x) => sentence(`connects to the tool server ${typeof x === "string" ? x.replace(/^mcp:/, "") : phraseOf(x)}`));
    }
    if (k === "needs") return eachOf(items, needLine);
    if (k === "unknown") return eachOf(items, (x) => sentence(`has a connection that this screen cannot describe: ${phraseOf(parsed(x))}`));
    return genericLines({ [k]: items });
  });
}

/** One grant of an access list (`studio_access`): who reads and who changes the records. */
function grantLine(obj: string, grant: unknown): string {
  if (!isObject(grant) || !has(grant, "role")) return sentence(`on ${recordsOf(obj)}, ${phraseOf(grant)}`);
  const parts: string[] = [];
  const read = field(grant, "read");
  if (read === "all") parts.push("reads all of them");
  else if (isObject(read) && Object.keys(read).length === 1 && has(read, "where")) parts.push(`reads those where ${phraseOf(read.where)}`);
  else if (has(grant, "read")) parts.push(`reads ${phraseOf(read)}`);
  const write = field(grant, "write");
  if (write === "all") parts.push("changes all of them");
  else if (has(grant, "write")) parts.push(`changes ${phraseOf(write)}`);
  if (has(grant, "hide")) parts.push(`does not see ${phraseOf(grant.hide)}`);
  const does = joinAnd(parts) || "has no right";
  return sentence(`on ${recordsOf(obj)}, the role ${phraseOf(grant.role)} ${does}${rest(grant, ["role", "read", "write", "hide"])}`);
}

function viewerLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  return Object.entries(v).flatMap(([k, items]) => {
    if (k === "roles" && Array.isArray(items)) {
      return items.length > 0 ? [sentence(`has the ${items.length === 1 ? "role" : "roles"} ${phraseOf(items)}`)] : [];
    }
    if ((k === "open" || k === "restricted") && Array.isArray(items)) {
      const who = k === "open" ? "everyone who opens the app sees" : "only some roles see";
      return items.length > 0 ? [sentence(`${who} ${manyRecords(items)}`)] : [];
    }
    if (k === "access" && isObject(items)) {
      return Object.entries(items).flatMap(([obj, grants]) => {
        const read = parsed(grants);
        return Array.isArray(read) && read.length > 0
          ? read.map((g) => grantLine(obj, g)) : [sentence(`access to ${recordsOf(obj)}: ${phraseOf(read)}`)];
      });
    }
    return genericLines({ [k]: items });
  });
}

function hookLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const each: Record<string, (x: unknown) => string> = {
    contributes: (x) => {
      if (typeof x === "string" && x.includes(":")) {
        const point = x.slice(0, x.indexOf(":"));
        const item = phraseOf(parsed(x.slice(x.indexOf(":") + 1)));
        return point === "?" ? sentence(`adds a part that this screen cannot describe: ${item}`)
          : sentence(`adds to the ${nameWords(point)} of another app: ${item}`);
      }
      return sentence(`adds ${phraseOf(parsed(x))}`);
    },
    slots: (x) => sentence(`has a slot: ${phraseOf(parsed(x))}`),
    needs: (x) => sentence(`needs from its host: ${phraseOf(parsed(x))}`),
    overrides: (x) => sentence(`replaces a part of another app: ${phraseOf(parsed(x))}`),
  };
  return Object.entries(v).flatMap(([k, items]) => {
    if (k === "extends") return items === null ? [] : [sentence(`builds on the app ${phraseOf(parsed(items))}`)];
    return has(each, k) ? eachOf(items, each[k]) : genericLines({ [k]: items });
  });
}

function runtimeLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  return Object.entries(v).flatMap(([k, items]) => {
    if (k === "kind") return [items === "none" ? "Runs no extra code." : sentence(`runs extra code of the type ${phraseOf(items)}`)];
    if (k === "packages" && isObject(items)) {
      const pins = Object.entries(items).map(([name, ver]) => `${phraseOf(name)} at version ${typeof ver === "string" ? ver : phraseOf(ver)}`);
      return pins.length > 0 ? [sentence(`uses the ${pins.length === 1 ? "library" : "libraries"} ${joinAnd(pins)}`)] : [];
    }
    return genericLines({ [k]: items });
  });
}

const privateLines = (v: unknown): string[] => eachOf(v, (row) => (isObject(row) && has(row, "object") && has(row, "field")
  ? sentence(`${phraseOf(row.field)} in ${recordsOf(row.object)} is private${rest(row, ["object", "field"], true)}`)
  : sentence(`private: ${phraseOf(row, true)}`)));

const unclassifiedLines = (v: unknown): string[] => (isObject(v)
  ? Object.entries(v).map(([k, x]) => sentence(`this screen cannot describe the part ${nameWords(k)}: ${phraseOf(parsed(x))}`))
  : genericLines(v));

function runAsLines(v: unknown): string[] {
  if (typeof v === "string" && v) return [`A run uses the access of ${v}, not of the person who starts it.`];
  return v === null || v === undefined ? [] : genericLines(v);
}

/** One rule as a sentence: its kind word, what that kind does, and its details. */
function ruleLine(obj: string, kind: string, rule: unknown): string {
  let found = parsed(rule);
  if (isObject(found) && found.kind === kind) found = Object.fromEntries(Object.entries(found).filter(([k]) => k !== "kind"));
  const details = isObject(found) && Object.keys(found).length === 0 ? "" : `: ${phraseOf(found)}`;
  if (kind === "?") return sentence(`a rule that this screen cannot describe, on ${recordsOf(obj)}${details}`);
  if (!has(RULE_REACH, kind)) return sentence(`a ${nameWords(kind)} rule on ${recordsOf(obj)}${details}`);
  const reach = RULE_REACH[kind];
  return sentence(`a ${nameWords(kind)} rule on ${recordsOf(obj)} ${reach.startsWith("a ") ? `is ${reach}` : reach}${details}`);
}

function ruleLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const out: string[] = [];
  const bare: string[] = [];
  for (const [obj, kinds] of Object.entries(v)) {
    if (isObject(kinds) && Object.keys(kinds).length === 0) bare.push(nameWords(obj));
    else if (isObject(kinds)) {
      for (const [kind, rules] of Object.entries(kinds)) {
        out.push(...(Array.isArray(rules) && rules.length === 0
          ? [sentence(`${recordsOf(obj)} have no ${nameWords(kind)} rule`)] : eachOf(rules, (r) => ruleLine(obj, kind, r))));
      }
    } else out.push(sentence(`the rules of ${recordsOf(obj)}: ${phraseOf(parsed(kinds))}`));
  }
  if (bare.length > 0) out.push(sentence(`${joinAnd(bare)} records have no rule`));
  return out;
}

const none = (found: unknown): boolean => found === null || (isObject(found) && Object.keys(found).length === 0);

/** `action_sets`: the fields that each action sets. */
function setLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const out: string[] = [];
  const bare: string[] = [];
  for (const [id, raw] of Object.entries(v)) {
    const found = parsed(raw);
    if (none(found)) bare.push(nameWords(id));
    else if (isObject(found)) {
      const sets = Object.entries(found).map(([k, x]) => `${keyWords(k)} to ${isObject(x) && filled(x) ? `(${phraseOf(x)})` : phraseOf(x)}`);
      out.push(sentence(`the action ${nameWords(id)} sets ${joinAnd(sets)}`));
    } else out.push(sentence(`the action ${nameWords(id)} sets ${phraseOf(found)}`));
  }
  if (bare.length > 0) out.unshift(sentence(`${bare.length === 1 ? "this action sets" : "these actions set"} no field: ${joinAnd(bare)}`));
  return out;
}

const order = (k: string): number => (FIELD_ORDER.includes(k) ? FIELD_ORDER.indexOf(k) : FIELD_ORDER.length);

/** One field: its key in words, then its type and what it links to, in brackets. */
function fieldPhrase(key: string, raw: unknown): string {
  const found = parsed(raw);
  const name = IDENT.test(key) ? nameWords(key) : phraseOf(parsed(key));
  if (!isObject(found)) return `${name} (${phraseOf(found)})`;
  const keys = Object.keys(found).sort((a, b) => order(a) - order(b) || (a < b ? -1 : a > b ? 1 : 0));
  const parts = keys.flatMap((k) => {
    const x = found[k];
    if (k === "type" && typeof x === "string") return [nameWords(x)];
    if (k === "to" && typeof x === "string") return [`links to ${recordsOf(x)}`];
    if (k === "lines" && typeof x === "string") return [`by the field ${nameWords(x)}`];
    if (k === "hot" && typeof x === "boolean") return [x ? "fast to filter" : "not fast to filter"];
    if (k === "many" && typeof x === "boolean") return [x ? "many values" : "one value"];
    if (k === "fill" && typeof x === "string" && has(FILL_WORDS, x)) return [FILL_WORDS[x]];
    // A reach key that holds null is not set. Any other key shows, also with null.
    return x === null && FIELD_ORDER.includes(k) ? [] : [`${keyWords(k)} ${phraseOf(x)}`];
  });
  return parts.length > 0 ? `${name} (${parts.join(", ")})` : name;
}

/** `fields`: one line for each object, with each field and its type. */
function fieldLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const groups = new Map<string, string[]>();
  for (const [label, raw] of Object.entries(v)) {
    const at = label.indexOf(".");
    const obj = at < 0 ? label : label.slice(0, at);
    if (!groups.has(obj)) groups.set(obj, []);
    groups.get(obj)?.push(fieldPhrase(at < 0 ? "" : label.slice(at + 1), raw));
  }
  return [...groups].map(([obj, fields]) => sentence(`${recordsOf(obj)} hold the fields ${joinAnd(fields)}`));
}

const recordLines = (v: unknown): string[] => (isObject(v) ? Object.entries(v).map(([obj, raw]) => {
  const found = parsed(raw);
  return isObject(found) && Object.keys(found).length === 1 && has(found, "tabs")
    ? sentence(`${recordsOf(obj)} show the tabs ${phraseOf(found.tabs)}`) : sentence(`${recordsOf(obj)} show ${phraseOf(found)}`);
}) : genericLines(v));

/** What a view source does: the records it reads, the action it runs, and the values. */
function sourcePhrase(found: Record<string, unknown>): string {
  const parts: string[] = [];
  if (has(found, "object")) parts.push(`reads ${recordsOf(found.object)}`);
  if (has(found, "action")) parts.push(`runs the action ${phraseOf(found.action)}`);
  const values = has(found, "args") ? `, with the values ${phraseOf(found.args)}` : "";
  return (joinAnd(parts) || "reads") + values + rest(found, ["object", "action", "args"]);
}

/** `view_sources`: what each view reads. */
function viewLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const out: string[] = [];
  const bare: string[] = [];
  for (const [id, raw] of Object.entries(v)) {
    const found = parsed(raw);
    if (none(found)) bare.push(nameWords(id));
    else out.push(sentence(isObject(found) ? `the view ${nameWords(id)} ${sourcePhrase(found)}` : `the view ${nameWords(id)} reads ${phraseOf(found)}`));
  }
  if (bare.length > 0) out.unshift(sentence(`${bare.length === 1 ? "this view has" : "these views have"} no source: ${joinAnd(bare)}`));
  return out;
}

const shellNeedLine = (raw: unknown): string => {
  const found = parsed(raw);
  if (!isObject(found) || !has(found, "object")) return sentence(`adds to the needs list of the shell: ${phraseOf(found)}`);
  const where = has(found, "where") ? `, where ${phraseOf(found.where)}` : "";
  return sentence(`shows ${recordsOf(found.object)} in the needs list of the shell${where}${rest(found, ["object", "where"])}`);
};

const appLines = (v: unknown): string[] => (isObject(v) ? Object.entries(v).map(([k, raw]) => {
  const found = parsed(raw);
  return found === null ? sentence(`the app has no ${keyWords(k, true)}`) : sentence(`the ${keyWords(k, true)} of the app is ${phraseOf(found)}`);
}) : genericLines(v));

/** `shapes`: the app keys, the rules, the action sets, the fields, the record pages, the view sources and the shell needs. */
function shapeLines(v: unknown): string[] {
  if (!isObject(v)) return genericLines(v);
  const each: Record<string, (x: unknown) => string[]> = {
    app: appLines, rules: ruleLines, action_sets: setLines, fields: fieldLines, records: recordLines,
    view_sources: viewLines, shell_needs: (x) => eachOf(x, shellNeedLine),
  };
  return Object.entries(v).flatMap(([k, part]) => (has(each, k) ? each[k](part) : genericLines({ [k]: part })));
}

/** The words of each key of the answer. A key that is not here gets `genericLines`. */
const WORD_PARTS: Record<string, (v: unknown) => string[]> = {
  reads: opsLines, writes: opsLines,
  links: (v) => eachOf(v, (x) => sentence(`reads ${recordsOf(parsed(x))}`)),
  app_reads: appReadLines, exports: exportLines,
  sends: sendsLines, connections: connectionLines, viewers: viewerLines,
  knowledge: (v) => eachOf(v, (x) => sentence(`reads the knowledge ${phraseOf(x)}`)),
  hooks: hookLines, runtime: runtimeLines, sensitive_fields: privateLines, unclassified: unclassifiedLines,
  shapes: shapeLines, run_as: runAsLines,
};

/**
 * The sentences of one key of the answer. A JSON text of the answer can hold an escaped character
 * that no person sees, and the parse makes it real. Each such character shows as a visible
 * `\uXXXX` escape, by the one rule of the approve screens (`showInvisible` of `approvalsModel.ts`).
 */
export const wordsOf = (key: string, value: unknown): string[] =>
  (has(WORD_PARTS, key) ? WORD_PARTS[key] : genericLines)(value).map(showInvisible);

/** The sections of the detail: one for each key of the answer, in the order of the answer, each line a sentence. */
export function sectionsOf(consent: Record<string, unknown>): ConsentSection[] {
  return Object.entries(consent).map(([key, value]) => ({
    key, label: showInvisible(labelOf(key)), lines: wordsOf(key, value).map((text) => ({ lead: null, text })),
  }));
}

// ── The plain summary ──────────────────────────────────────────────────────

export type PlainKey = "does" | "reads" | "changes" | "sees" | "sends" | "runs";

export interface PlainRow {
  key: PlainKey;
  label: string;
  lines: string[];
}

export const PLAIN_LABELS: Record<string, string> = {
  does: "What it does",
  reads: "What it reads",
  changes: "What it changes",
  sees: "Who sees it",
  sends: "What it sends",
  runs: "Where it runs",
};
export const RUNS_LINE = "In each person's browser, with their own access.";
/** A connection with `as: org` uses one shared account, so a run does not use the access of each person. */
export const sharedRunLine = (names: string[]): string =>
  `Uses one shared account, not the access of each person, for: ${names.join(", ")}.`;
export const NOTHING_LINE = "Nothing.";

const list = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : []);
const rowsOf = (v: unknown): Array<Record<string, unknown> & { object: string }> => (Array.isArray(v)
  ? v.filter((r): r is Record<string, unknown> & { object: string } => isObject(r) && typeof r.object === "string") : []);
const objectsOf = (v: unknown): string[] => (Array.isArray(v)
  ? v.flatMap((r) => (isObject(r) && typeof r.object === "string" ? [r.object] : [])) : []);

const names = (v: unknown): string => list(v).map(humanName).join(", ");

/** What a core read of another app reads, in words (BRAIN-8a). The twin is `_CORE_READ_WORDS` in `studio_tools.py`. */
export const CORE_READ_WORDS: Readonly<Record<string, string>> = {
  "crm.list_leads": "CRM leads", "crm.get_lead": "CRM leads",
  "crm.list_deals": "CRM deals", "crm.get_deal": "CRM deals",
  "crm.list_contacts": "CRM contacts", "crm.get_contact": "CRM contacts",
  "crm.list_organizations": "CRM companies", "crm.get_organization": "CRM companies",
  "projects.list_tasks": "project tasks", "projects.get_task": "project tasks",
};

/** What a core write of another app does, in words (BRAIN-8c). The twin is `_CORE_WRITE_WORDS` in `studio_tools.py`. */
export const CORE_WRITE_WORDS: Readonly<Record<string, string>> = {
  "crm.update_deal": "Changes CRM deals",
  "projects.create_task": "Adds project tasks",
};

/** How a core write runs, after its words (BRAIN-8c). */
const CORE_WRITE_HOW = "after an approval each time, with the access of the person who uses it.";

/** The words of the core reads and of the core writes, each once, and the other door ops. */
function coreReads(ops: string[]): { reads: string[]; writes: string[]; others: string[] } {
  const known = (o: string) => Object.hasOwn(CORE_READ_WORDS, o);
  const writes = (o: string) => Object.hasOwn(CORE_WRITE_WORDS, o);
  return {
    reads: [...new Set(ops.filter(known).map((o) => CORE_READ_WORDS[o]))],
    writes: [...new Set(ops.filter(writes).map((o) => CORE_WRITE_WORDS[o]))],
    others: ops.filter((o) => !known(o) && !writes(o)),
  };
}

/** The label of each object by name, for the plain summary. An object with no label has no entry. */
export function objectLabels(objects: ReadonlyArray<{ name: string; label: string | null }>): Record<string, string> {
  return Object.fromEntries(objects.flatMap((o) => (o.label?.trim() ? [[o.name, o.label.trim()]] : [])));
}

/** "a", "a and b", "a, b and c". */
const joinAnd = (items: string[]): string => (items.length < 2
  ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

/** The plural of the last word: "reply" gives "replies", "box" gives "boxes", "ticket" gives "tickets". */
export function pluralOf(phrase: string): string {
  if (/[^aeiou]y$/i.test(phrase)) return `${phrase.slice(0, -1)}ies`;
  if (/(s|x|z|ch|sh)$/i.test(phrase)) return `${phrase}es`;
  return `${phrase}s`;
}

/** How each operation reads in a sentence about what the app does. */
const OP_VERBS: Record<string, string> = {
  list: "looks through",
  get: "opens",
  create: "adds",
  update: "edits",
  delete: "removes",
  aggregate: "counts",
  tree: "looks through the tree of",
  history: "reads the history of",
  render: "makes documents from",
  runs: "reads the runs of",
};

/** The display name of a connection: "gmail" reads "Gmail". The same table as `providerLabel`. */
export const connectionName = (name: string): string => providerLabel(name);

/**
 * The six rows of the install dialog, in plain words. It walks the same answer as `sectionsOf`, so a
 * part that this summary does not name still shows in the detail. The Python twin is `_plain_rows` in
 * `acb_skills/studio_tools.py`. Both fences read the one case in `tests/fixtures/install_words_cases.json`. `purpose` is the line
 * that the app states for itself, and `labels` holds the label of each object. A page that has neither
 * gets a line from the names of the records.
 */
export function plainSummaryOf(
  consent: Record<string, unknown>, purpose?: string | null, labels: Record<string, string> = {},
): PlainRow[] {
  const get = (k: string): Record<string, unknown> => (isObject(consent[k]) ? (consent[k] as Record<string, unknown>) : {});
  const reads = objectsOf(consent.reads);
  const writes = objectsOf(consent.writes);
  const all = [...new Set([...reads, ...writes])];
  /** "Ticket replies" for a list. The label of the object wins, and else its name in words. */
  const plural = (name: string): string => sentenceCase(pluralOf(labels[name] ?? humanName(name)));
  /** "replies" in a sentence: an object named after another ("ticket_reply" after "ticket") drops that name. */
  const noun = (name: string): string => {
    if (labels[name]) return pluralOf(labels[name]).toLowerCase();
    const parent = all.find((o) => o !== name && name.startsWith(`${o}_`));
    return pluralOf(humanName(parent ? name.slice(parent.length + 1) : name)).toLowerCase();
  };
  const plurals = (v: unknown): string => joinAnd(list(v).map(plural));

  const does: string[] = [];
  if (purpose?.trim()) does.push(purpose.trim());
  else if (all.length > 0) does.push(`Keeps your ${joinAnd(all.map(noun))}.`);
  const odd = Object.entries(get("unclassified")).filter(([, x]) => !isEmpty(x)).map(([k]) => humanName(k));
  if (odd.length > 0) does.push(`Has parts that this screen cannot describe: ${odd.join(", ")}.`);
  if (does.length === 0) does.push("This app holds no records of its own.");

  const readLines: string[] = [];
  if (reads.length > 0) readLines.push(`${joinAnd(reads.map(plural))}.`);
  const links = names(consent.links);
  if (links) readLines.push(`Records of other apps: ${links}.`);
  const core = coreReads(list(get("sends").door_ops));
  if (core.reads.length > 0) readLines.push(`With the access of the person who uses it: ${core.reads.join(", ")}.`);
  const apps = new Map<string, string[]>();
  for (const r of rowsOf(consent.app_reads)) apps.set(String(r.app), [...(apps.get(String(r.app)) ?? []), humanName(r.object)]);
  for (const [app, objects] of apps) readLines.push(`Reads from ${app}: ${joinAnd(objects)}, with the access of the person who uses it.`);
  const knowledge = names(consent.knowledge);
  if (knowledge) readLines.push(`Knowledge: ${knowledge}.`);

  const changeLines = (Array.isArray(consent.writes) ? consent.writes : []).flatMap((r) => {
    if (!isObject(r) || typeof r.object !== "string") return [];
    const verbs = [...new Set(list(r.ops).map((o) => OP_VERBS[o] ?? humanName(o)))];
    return [`${sentenceCase(joinAnd(verbs.length > 0 ? verbs : ["changes"]))} ${noun(r.object)}.`];
  });
  for (const words of core.writes) changeLines.push(`${words}, ${CORE_WRITE_HOW}`);
  const hooks = get("hooks");
  if (!isEmpty(hooks)) changeLines.push("Adds parts to the shell or to other apps.");

  const viewers = get("viewers");
  const seesLines: string[] = [];
  const open = plurals(viewers.open);
  const restricted = plurals(viewers.restricted);
  if (open) seesLines.push(`Everyone who opens the app sees: ${open}.`);
  if (restricted) seesLines.push(`Only some roles see: ${restricted}.`);
  if (seesLines.length === 0) seesLines.push("Everyone who opens the app.");
  for (const r of rowsOf(consent.exports)) {
    const given = `${joinAnd(list(r.fields).map(humanName))} in ${humanName(r.object)}`;
    seesLines.push(`Other apps can read: ${given}, with the access of the person who uses them.`);
    if ("copy" in r) seesLines.push(`Other apps can keep a copy of: ${given}. ${COPY_HOW}`);
  }
  const sensitive = (Array.isArray(consent.sensitive_fields) ? consent.sensitive_fields : []).flatMap((r) =>
    (isObject(r) && typeof r.object === "string" && typeof r.field === "string"
      ? [`${humanName(r.field)} in ${noun(r.object)}`] : []));
  if (sensitive.length > 0) seesLines.push(`Marked private: ${sensitive.join(", ")}.`);

  const sends = get("sends");
  const sendLines: string[] = [];
  const through = list(sends.integrations).map(connectionName).join(", ");
  if (through) sendLines.push(`Sends through: ${through}.`);
  const tools = names(sends.mcp_tools);
  if (tools) sendLines.push(`Calls tools of other services: ${tools}.`);
  const flows = names(sends.workflows);
  if (flows) sendLines.push(`Starts workflows: ${flows}.`);
  if (list(sends.app_workflows).length > 0) sendLines.push("Runs workflows of its own.");
  const logic = names(sends.logic);
  if (logic) sendLines.push(`Runs logic: ${logic}.`);
  const doors = names(core.others);
  if (doors) sendLines.push(`Uses actions of other apps: ${doors}.`);
  const unknown = names(sends.unknown);
  if (unknown) sendLines.push(`Uses actions that this screen cannot describe: ${unknown}.`);
  const connections = get("connections");
  const sent = new Set(list(sends.integrations));
  const connected = [...list(connections.providers), ...list(connections.mcp_servers)].filter((c) => !sent.has(c));
  if (connected.length > 0) sendLines.push(`Connects to: ${connected.map(connectionName).join(", ")}.`);
  const needs = Array.isArray(connections.needs) ? connections.needs.filter(isObject) : [];
  const shared = needs.filter((n) => n.as === "org" && typeof n.name === "string").map((n) => connectionName(n.name as string));
  if (shared.length > 0) sendLines.push(`Uses one shared account for: ${shared.join(", ")}.`);
  const unreadable = names(connections.unknown);
  if (unreadable) sendLines.push(`Has connection items that this screen cannot describe: ${unreadable}.`);

  const runtime = get("runtime");
  const kind = typeof runtime.kind === "string" ? runtime.kind : "none";
  const runLines: string[] = [];
  const named = typeof consent.run_as === "string" && consent.run_as ? consent.run_as : null;
  runLines.push(named || shared.length > 0 ? "In each person's browser." : RUNS_LINE);
  if (named) runLines.push(`A run uses the access of ${named}, not of the person who starts it.`);
  if (shared.length > 0) runLines.push(sharedRunLine(shared));
  if (kind !== "none") runLines.push(`Part of it runs as ${humanName(kind)} code on a server.`);

  // A name or the purpose of the manifest can hold a character that no person sees: it shows as an escape.
  const row = (key: PlainKey, lines: string[], empty = NOTHING_LINE): PlainRow =>
    ({ key, label: PLAIN_LABELS[key], lines: lines.length > 0 ? lines.map(showInvisible) : [empty] });
  return [
    row("does", does), row("reads", readLines), row("changes", changeLines, "Nothing. It does not change records."),
    row("sees", seesLines), row("sends", sendLines, rowsOf(consent.exports).length > 0 ? QUIET_BUT_EXPORTS : "Nothing leaves this app."), row("runs", runLines),
  ];
}

/** The title of the dialog for a scope: `org` or `group:<slug>`. */
export function scopeTitle(scope: string): string {
  return scope === "org" ? "Install for the team" : `Install for the group ${scope.replace(/^group:/, "")}`;
}

/** The words of the button in the app bar. It opens the dialog, and the dialog holds the action. */
export function triggerLabel(a: ConsentAnswer, scope: string): string {
  const action = actionOf(a);
  if (action.kind === "done") return "Installed ✓";
  if (action.kind === "install") return scopeTitle(scope);
  return action.kind === "approve" ? "Review the update" : "Update for the team";
}
