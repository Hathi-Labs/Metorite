/**
 * The Explorer tree of the Studio IDE (`ai_studio.md` §6.3, slice G3a).
 *
 * `buildOutline` turns the DRAFT manifest into a tree: the app, then seven branches. Under the app frame flag it adds a Pages and a Rail branch. The
 * tree is the same for a small app and a large one. A branch with nothing in it shows a
 * muted "None yet" child, so a member sees what a complex app can hold. The function is
 * pure and never throws: a manifest that is not an object gives an empty tree and a hint.
 *
 * STU-CF-R2 (task 5548): the one IDE does not draw that tree. Its left pane draws the draft
 * FILES first (`fileOutline`), and the manifest model folds into ONE "Settings" node
 * (`settingsNode`). Settings holds only the branches that have a part, so it never shows a
 * "None yet" row.
 */
import { buildFileTree, type FileTreeDir } from "@/lib/code/fileTree";

import type { Reveal } from "./codeReveal";
import type { FormPart } from "./fileForms";
import type { StudioManifest } from "./manifest";
import { pagesView, railView } from "./pagesTabModel";

/** The options of `buildOutline`. */
export interface OutlineOptions {
  /** True under the app frame flag. The tree then holds the Pages and Rail branches. Default false. */
  frame?: boolean;
  /**
   * The draft files (G8c). The tree then holds a Files branch, with one node for each path. Pass
   * null or leave it out to keep the branch out of sight: a member with no files and no right to
   * write has no Files branch.
   */
  files?: { paths: readonly string[] } | null;
}

export type OutlineKind =
  | "app" | "branch" | "object" | "field" | "view" | "action" | "rule" | "workflow" | "skill" | "code" | "page" | "rail" | "file" | "none"
  | "folder" | "settings";

/** The centre tab that a click on a node shows. */
export type OutlineTab = "preview" | "data" | "views" | "pages" | "code" | "files";

export interface OutlineNode {
  /** Unique in the tree. */
  id: string;
  kind: OutlineKind;
  label: string;
  /** The muted words after the label: a type, a count, a block. */
  hint?: string;
  /** The object that a click selects, for an object, a field or a rule of it. */
  object?: string;
  /** The tab that a click shows. */
  tab?: OutlineTab;
  /** The page of the Pages tab that a click puts in focus. The page keeps it in local state. */
  page?: string;
  /** The draft file that a click opens in the Files tab: its path. */
  file?: string;
  /** ONE-4: the part that a click opens as a form, with a switch to its code. */
  part?: FormPart;
  /** Where the Code tab scrolls to, for a part that has no tab of its own. */
  reveal?: Reveal;
  children?: OutlineNode[];
}

export interface Outline {
  /** The app node, or null when the manifest is not one. */
  root: OutlineNode | null;
  /** The sentence for an empty tree: what happened and the next step. Null when the tree stands. */
  hint: string | null;
}

export const NONE_YET = "None yet";
export const EMPTY_HINT =
  "The draft is empty or not readable. Ask Mira what the app should track, and the parts show here.";

/** The seven branches, in order. The ids are the ones that `branchOf` returns. */
export const BRANCHES = ["data", "views", "actions", "rules", "workflows", "skill", "code"] as const;
export type BranchId = (typeof BRANCHES)[number] | "pages" | "rail" | "files";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const list = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter(isObject) : []);
const text = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

const none = (branch: string): OutlineNode => ({ id: `${branch}:none`, kind: "none", label: NONE_YET });

const branch = (id: BranchId, label: string, tab: OutlineTab, children: OutlineNode[]): OutlineNode => ({
  id: `branch:${id}`, kind: "branch", label, hint: children.length ? String(children.length) : undefined, tab,
  children: children.length ? children : [none(id)],
});

function fieldNode(object: string, f: Record<string, unknown>, i: number): OutlineNode {
  const key = text(f.key) || `field ${i + 1}`;
  const type = text(f.type);
  return {
    id: `field:${object}:${key}:${i}`, kind: "field", label: text(f.label) || key,
    hint: f.required === true ? `${type} · required` : type || undefined, object, tab: "data",
    part: { kind: "object", name: object },
  };
}

function ruleNodes(manifest: Record<string, unknown>): OutlineNode[] {
  const out: OutlineNode[] = [];
  for (const o of list(manifest.objects)) {
    const object = text(o.name);
    const rules = Array.isArray(o.rules) ? o.rules.filter(isObject) : [];
    rules.forEach((r, i) => {
      out.push({
        id: `rule:${object}:${i}`, kind: "rule", label: `${object || "object"} · ${text(r.name) || text(r.kind) || `rule ${i + 1}`}`,
        hint: text(r.kind) || undefined, object, tab: "data", part: object ? { kind: "object", name: object } : undefined,
      });
    });
  }
  return out;
}

/** The entries of `contributes`, one node per point. The manifest has no other code part yet. */
function codeNodes(manifest: Record<string, unknown>): OutlineNode[] {
  const c = manifest.contributes;
  if (!isObject(c)) return [];
  return Object.entries(c)
    .filter(([, entries]) => Array.isArray(entries) && entries.length > 0)
    .map(([point, entries]) => ({
      id: `code:${point}`, kind: "code" as const, label: point, hint: `${(entries as unknown[]).length}`, tab: "code" as const,
    }));
}

/** The Files branch (G8c): one node for each draft file, in the order given. A click opens the Files tab. */
function filesBranch(paths: readonly string[]): OutlineNode {
  return branch("files", "Files", "files", paths.map((path): OutlineNode => ({
    id: `file:${path}`, kind: "file", label: path, tab: "files", file: path,
  })));
}

/** The Pages branch and the Rail branch. Every label is read-only text, and a click opens the Pages tab. */
function frameBranches(manifest: unknown): OutlineNode[] {
  const pages = pagesView(manifest);
  // ONE-4: a declared page opens as its form. A built-in page is in no list of the draft, so it has no form.
  const pagePart = (id: string): FormPart | undefined => (pages.declared ? { kind: "page", name: id } : undefined);
  const pageNodes = pages.pages.map((p): OutlineNode => ({
    id: `page:${p.id}`, kind: "page", label: p.title || p.id, hint: p.title ? p.id : undefined, tab: "pages", page: p.id, part: pagePart(p.id),
    children: p.parts.length
      ? p.parts.map((t, i): OutlineNode => ({ id: `page:${p.id}:part:${i}`, kind: "view", label: t, tab: "pages", page: p.id, part: pagePart(p.id) }))
      : undefined,
  }));
  const rail = railView(manifest);
  const railNodes = rail.sections.map((s, i): OutlineNode => ({
    id: `rail:${i}`, kind: "rail", label: s.title || "Default rail", tab: "pages",
    hint: s.rows.length ? String(s.rows.length) : undefined,
    children: s.rows.length
      ? s.rows.map((r, j): OutlineNode => ({
        id: `rail:${i}:${j}`, kind: "rail", label: r.label || r.pageName, hint: r.page, tab: "pages", page: r.page,
      }))
      : undefined,
  }));
  return [
    branch("pages", "Pages", "pages", pageNodes),
    branch("rail", "Rail", "pages", railNodes),
  ];
}

/** The branches of the manifest model, in order. The Files branch is not one of them. */
function modelBranches(m: Record<string, unknown>, opts: OutlineOptions): OutlineNode[] {
  const objects = list(m.objects).map((o, i): OutlineNode => {
    const key = text(o.name) || `object ${i + 1}`;
    // ONE-4: an object with no name is in no form, so its fields open no form either.
    const fields = list(o.fields).map((f, j) => fieldNode(key, f, j)).map((n) => (text(o.name) ? n : { ...n, part: undefined }));
    return {
      id: `object:${key}`, kind: "object", label: text(o.label) || key, object: key, tab: "preview",
      part: text(o.name) ? { kind: "object", name: key } : undefined,
      hint: fields.length ? `${fields.length} field${fields.length === 1 ? "" : "s"}` : undefined,
      children: fields.length ? fields : undefined,
    };
  });
  const views = list(m.views).map((v, i): OutlineNode => ({
    id: `view:${text(v.id) || i}`, kind: "view", label: text(v.title) || text(v.id) || `view ${i + 1}`,
    hint: text(v.block) || undefined, object: text(v.object) || undefined, tab: "views",
    part: text(v.id) ? { kind: "view", name: text(v.id) } : undefined,
  }));
  const actions = list(m.actions).map((a, i): OutlineNode => ({
    id: `action:${text(a.id) || i}`, kind: "action", label: text(a.title) || text(a.id) || `action ${i + 1}`,
    hint: text(a.uses) || undefined, tab: "code",
    reveal: { section: "actions", needle: `"id": ${JSON.stringify(text(a.id))}` },
  }));
  const workflows = list(m.workflows).map((w, i): OutlineNode => ({
    id: `workflow:${text(w.id) || i}`, kind: "workflow", label: text(w.id) || `workflow ${i + 1}`, tab: "code",
    reveal: { section: "workflows", needle: `"id": ${JSON.stringify(text(w.id))}` },
  }));
  const skill: OutlineNode[] = isObject(m.skill)
    ? [{ id: "skill:main", kind: "skill", label: text(m.skill.description) || "Skill", tab: "code", reveal: { section: "skill", needle: '"skill"' } }]
    : [];

  return [
    branch("data", "Data", "data", objects),
    branch("views", "Views", "views", views),
    ...(opts.frame ? frameBranches(m) : []),
    branch("actions", "Actions", "code", actions),
    branch("rules", "Rules", "data", ruleNodes(m)),
    ...(opts.files ? [filesBranch(opts.files.paths)] : []),
    branch("workflows", "Workflows", "code", workflows),
    branch("skill", "Skill", "code", skill),
    branch("code", "Code blocks", "code", codeNodes(m)),
  ];
}

export function buildOutline(manifest: unknown, opts: OutlineOptions = {}): Outline {
  if (!isObject(manifest)) return { root: null, hint: EMPTY_HINT };
  const m = manifest as Partial<Record<keyof StudioManifest, unknown>> & Record<string, unknown>;
  const name = text(m.name) || text(m.id) || "Untitled app";
  return { hint: null, root: { id: "app", kind: "app", label: name, tab: "preview", children: modelBranches(m, opts) } };
}

/** Each field of a branch keeps one mark: "*" when it is required, and no type. */
function shortHints(node: OutlineNode): OutlineNode {
  const hint = node.kind === "field" ? (node.hint?.endsWith("· required") ? "*" : undefined) : node.hint;
  return { ...node, hint, children: node.children?.map(shortHints) };
}

/**
 * STU-CF-R2: the one "Settings" node of the one IDE. It holds each branch of the manifest model
 * that has a part. The built-in pages and the default rail are not parts of the draft, so Pages
 * and Rail show only when the draft declares them. Null when no branch has a part.
 */
export function settingsNode(manifest: unknown, opts: Pick<OutlineOptions, "frame"> = {}): OutlineNode | null {
  if (!isObject(manifest)) return null;
  const declared = (id: string) => (id === "branch:pages" ? list(manifest.pages).length > 0 : id === "branch:rail" ? list(manifest.nav).length > 0 : true);
  const children = modelBranches(manifest, { frame: opts.frame })
    .filter((b) => declared(b.id) && !b.children?.every((c) => c.kind === "none"))
    // The pane is narrow. The long grant text of an action would cut the action name, and the
    // type of a field would cut the field name. So a field keeps only its required mark, and
    // its form shows the type.
    .map((b) => (b.id === "branch:actions" ? { ...b, children: b.children?.map((c) => ({ ...c, hint: undefined })) } : b))
    .map(shortHints);
  return children.length ? { id: "settings", kind: "settings", label: "Settings", children } : null;
}

/** The order of the folders of an app, as the app reads. Each other folder follows by name. */
const FOLDER_ORDER = ["screens", "components", "lib", "data", "server", "workflows", "modules", "tests"];
const rank = (name: string): number => {
  const i = FOLDER_ORDER.indexOf(name);
  return i === -1 ? FOLDER_ORDER.length : i;
};
const byName = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

/**
 * STU-CF-R2: the draft files as a real folder tree (`buildFileTree`). Folders come first, in the
 * order of an app. The files of a level follow, by name. A file node carries its full path.
 */
export function fileOutline(paths: readonly string[]): OutlineNode[] {
  const walk = (dir: FileTreeDir, prefix: string): OutlineNode[] => [
    ...[...dir.dirs.keys()].sort((a, b) => rank(a) - rank(b) || byName(a, b)).map((name): OutlineNode => ({
      id: `dir:${prefix}${name}`, kind: "folder", label: name, children: walk(dir.dirs.get(name)!, `${prefix}${name}/`),
    })),
    ...[...dir.files].sort((a, b) => byName(a.path, b.path)).map((f): OutlineNode => ({
      id: `file:${f.path}`, kind: "file", label: f.path.slice(prefix.length), file: f.path, tab: "files",
    })),
  ];
  return walk(buildFileTree(paths.map((path) => ({ path }))), "");
}

/**
 * A row that only opens and closes: a click on it picks nothing. In the one IDE (`oneIde`) a branch
 * under Settings is one too, so to open "Data" or "Actions" never leaves the tree for another view.
 */
export const rowOnlyOpens = (kind: OutlineKind, oneIde: boolean): boolean =>
  kind === "folder" || kind === "settings" || (oneIde && kind === "branch");

/** Every id of a node that has children, so the page can open the tree. */
export function branchIds(outline: Outline): string[] {
  const out: string[] = [];
  const walk = (n: OutlineNode) => {
    if (n.children?.length) { out.push(n.id); n.children.forEach(walk); }
  };
  if (outline.root) walk(outline.root);
  return out;
}
