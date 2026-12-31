/**
 * Projects · what the row menu on a PROJECT offers (WS-27bg slice 2).
 *
 * The third registry scope in this app, and the sibling of the two D-PM-23
 * already reconciled: `commands.ts` acts on the **page**, `taskMenu.ts` on the
 * **task under the pointer**, and this on the **project under the pointer**.
 * D-PM-23's condition applies, but note what it does and does NOT mean here.
 * The scopes stay disjoint by ACTING on different things — every entry below
 * receives the project under the pointer and can reach neither a task nor the
 * page, which `projectMenu.test.ts` asserts. It is deliberately NOT a
 * label-disjointness rule: archiving a task and archiving a project are
 * different actions that legitimately share a verb, on menus that open from
 * different rows, and a test forbidding that would be a fence against a
 * non-violation.
 *
 * Pure: no React, no DOM, no API client. The rules that are wrong-but-plausible
 * (offering "Pause" on a project that is already paused, offering Unarchive on
 * a project nobody archived, ticking the wrong state) are assertions rather
 * than clicks nobody can run in a node test runner.
 *
 * ## One menu, two ways in (owner directive 2026-09-06)
 *
 * The same list opens from a right-click AND from the row's own three-dot
 * button. A menu reachable only by right-click is a menu most people never
 * find, and the owner asked for both after using a product that offers both.
 * The button is the discovery path and the right-click is the fast one, so
 * they must not drift — which is why they share this one builder rather than
 * each assembling their own items.
 *
 * ## Which vocabulary appears on which row, and why they differ
 *
 * Tags and custom fields are ROOT-scoped: one set per space, inherited by
 * everything under it. Offering their editors on a leaf would say the leaf has
 * a set of its own, which it does not. `nodeLevel()` already calls a root
 * 'space', so for those the level test and the scope are the same test.
 *
 * ⚠️ **Statuses are the exception, since migration 196 (2026-09-06).** A
 * project may now own its lanes — `owns_statuses` — so "is this a space" and
 * "may this own statuses" stopped being one question. `hasStatusSet()` is the
 * second one, and it excludes only a folder. This menu kept the old test for
 * ten days after the model changed, which left the feature reachable from the
 * header menu and the command palette but not from the row somebody actually
 * right-clicks (owner report, 2026-09-16).
 *
 * ## Delete, and why it is last
 *
 * `DELETE /projects/nodes/{id}` is an unrecoverable cascade over the subtree,
 * every task and every grant. It had no control in the UI at all until this
 * slice, which satisfied *"archive is the default affordance and delete is
 * deliberately harder to reach"* (spec §9.8.4) by making delete unreachable —
 * and also left a member unable to remove a project they created by mistake.
 *
 * So it is offered, and the ranking is the whole design. Delete is the LAST
 * entry, alone in its own group below Archive, and it carries `danger` so it
 * draws in the destructive colour. It opens a dialog that reads the real
 * subtree counts before asking, and will not enable its button until the
 * project's name is typed back. Archive is one click; delete is a menu, a
 * dialog, a count and a name. That distance IS the ranking the spec asks for.
 *
 * ## What this deliberately does NOT offer, and why
 *
 * **Copy link, Favourite, Duplicate, Sharing.** Four entries the owner's
 * reference product carries that we have no feature behind: selection lives in
 * page state with no `?project=` deep link to copy, nothing stores a favourite,
 * no endpoint duplicates a subtree, and Projects has no sharing surface — the
 * grants exist, the screen does not. A menu entry for a feature we do not have
 * is a bug report waiting to be filed.
 *
 * **The bulk close on Stop.** D-PM-26 says stopping a project should OFFER to
 * close its open tasks. That offer is a modal plus a bulk call plus a count the
 * user must be shown before agreeing, and it is deferred to its own slice
 * rather than smuggled in as a side effect of a menu item — which is precisely
 * the shape D-PM-26 forbids for the state change itself.
 */

import { PROJECT_STATES, PROJECT_STATE_ORDER } from "@/lib/statusAccent";

import type { ProjectRow } from "./api";
import { GITHUB_REPO_LABEL, takesRepo } from "./githubRepo";
import { HISTORY_LABEL } from "./projectHistory";
import {
  type ChildOption,
  hasRunState,
  hasStatusSet,
  type NodeLevel,
  ownState,
} from "./tree";

/** WS-39 SP-3a — the one label of the work-style picker, on every door. */
export const WORK_STYLE_LABEL = "How this team works";

/**
 * One menu entry, in terms with no React in them.
 *
 * `icon` is a Lucide NAME, not a component — the same split `taskMenu.ts`
 * makes, so this module stays testable in a node runner and the surface does
 * the `themedIcon()` conversion at the one place it renders.
 */
export type ProjectMenuItem =
  | {
      kind: "item";
      label: string;
      icon?: string;
      checked?: boolean;
      /**
       * Draw this entry in the destructive colour. `ContextMenu` has carried
       * the flag since it was promoted; nothing on a project menu had earned
       * it until Delete.
       */
      danger?: boolean;
      /**
       * A run-state row names its state here, and the surface draws the
       * state's mark from `lib/stateMark.ts` instead of `icon`. The key, not
       * a component, so this module stays free of React. `icon` stays set as
       * the Lucide fallback for any surface that cannot draw a mark.
       */
      runState?: string;
      onSelect: () => void;
    }
  | { kind: "label"; label: string }
  | { kind: "sep" };

/** What the menu can do. Supplied by the surface; none of it happens here. */
export interface ProjectMenuHandlers {
  onSetState: (project: ProjectRow, state: string) => void;
  onArchive: (project: ProjectRow) => void;
  onUnarchive: (project: ProjectRow) => void;
  /** Commit a new name. The surface owns the write, the toast and the refetch. */
  onRename: (project: ProjectRow, name: string) => void;
  /**
   * Open the delete confirmation for this project.
   *
   * ⚠️ **It opens a dialog. It does NOT delete.** The cascade is unrecoverable
   * and the counts are only knowable from a read, so the surface asks first —
   * see this module's header for why the ranking matters more than the entry.
   *
   * ⚠️ **`level` travels with the row, because the row alone cannot say what
   * it is.** A level is kind PLUS depth, and only the caller knows the depth.
   * Without it the confirmation calls a space a "project" — and a space is not
   * a project (owner directive, 2026-08-31). Destroying one is the largest
   * destructive act in the product and must not be worded as a leaf's.
   *
   * Optional: a tree the caller cannot write to omits it, and the entry does
   * not appear at all.
   */
  onDelete?: (project: ProjectRow, level: NodeLevel) => void;
  /**
   * WS-64 OP-10 (D-OP-16). Open the confirmation that turns this FOLDER
   * into a project. It opens a dialog and does not convert.
   *
   * Offered only on a folder whose row says `can_convert: true`, because
   * the server decides who may. Optional, so a tree that cannot write
   * omits it.
   */
  onConvert?: (project: ProjectRow) => void;
  /**
   * WS-39 TPL-1b. Open the "Save as template" dialog for this project. It
   * opens a dialog and saves nothing. The page passes it only while
   * `PROJECTS_TEMPLATES_ORGS` holds the org, so the entry is absent otherwise.
   * Offered on a project and a subproject, because a space and a folder hold
   * no tasks.
   */
  onSaveAsTemplate?: (project: ProjectRow) => void;
  /**
   * WS-39 TPL-1b. Open the picker for a new project from a template, under
   * this row. Its presence adds the "New from template…" create option.
   */
  onNewFromTemplate?: (parent: ProjectRow) => void;
  /**
   * WS-SF SF-7a (task 4380). Open "GitHub repository" for this project. The
   * page passes it only while the read of the link answers, so a dark org has
   * no entry. Offered on a company project and a subproject only.
   */
  onGitHubRepo?: (project: ProjectRow) => void;
  /**
   * WS-64 PJM-2 (D-OP-18). Open the Members dialog of this project. The page
   * passes it only while projects have members. Never on a personal node,
   * because it is not shared (D-OP-2).
   */
  onShare?: (project: ProjectRow) => void;
  /**
   * WS-39 LOG-1. Open the history of this project, folder or space. The page
   * passes it only while the tree says `history: true`, so a dark org has no
   * entry.
   */
  onHistory?: (project: ProjectRow) => void;
}

/**
 * View state the menu can raise, as opposed to writes it can perform.
 *
 * Kept as a SECOND parameter rather than folded into `ProjectMenuHandlers`
 * because the two have different owners: the handlers come from the page (they
 * PATCH, toast and refetch), while "put this row into its rename field" is the
 * tree's own local state and belongs nowhere near the page. Merging them would
 * force the page to hold a `beginRename` it cannot implement.
 *
 * Every field below is optional, and an absent one drops its entry rather than
 * greying it. A read-only tree therefore gets a menu of exactly what it can do,
 * and the same builder serves both.
 */
export interface ProjectMenuUi {
  /** Swap the row's label for its inline rename field. */
  onBeginRename: () => void;
  /**
   * WS-27bk §9.12.4 — open the "Move to…" picker for this row.
   *
   * ⚠️ **This is the KEYBOARD path, and it ships before the drag.** A tree
   * whose only re-parent gesture is a mouse drag excludes anybody who does not
   * use one. It also teaches the grammar: the picker greys what the server
   * would refuse and says why, so the rule arrives before the error.
   *
   * Optional, so a read-only tree omits it.
   */
  onMove?: () => void;
  /**
   * Open Space Settings — name, icon, icon colour (migration 194). Offered
   * on a SPACE only, and optional so a read-only tree can omit it.
   */
  onOpenSettings?: () => void;
  /**
   * Create a child of this row. Paired with `createOptions` — the grammar
   * decides WHICH children are legal (`childCreationOptions`), and passing the
   * options in rather than re-deriving them here keeps that one decision in
   * `tree.ts` where the `+` button already reads it.
   */
  onCreate?: (option: ChildOption) => void;
  createOptions?: readonly ChildOption[];
  /**
   * The root-scoped vocabularies, and the archive policy.
   *
   * ⚠️ Tags and custom fields are offered on every level and the CALLER
   * resolves the root — see the note at the call site. Lifecycle and Space
   * settings stay space-only, because those really are properties of the
   * space rather than of a set it owns.
   */
  onManageFields?: () => void;
  onManageStatuses?: () => void;
  onManageTags?: () => void;
  onManageLifecycle?: () => void;
  /**
   * WS-39 SP-3a — "How this team works", the work-style picker
   * (`WorkStyleDialog`). Offered on EVERY level: the style sits on any node,
   * set by hand, with no inheritance (`project_management_app.md` §13.1).
   */
  onWorkStyle?: () => void;
}

/**
 * The items for one project row.
 *
 * The state list is built from `PROJECT_STATE_ORDER`, so a state added to the
 * vocabulary appears here without an edit — and one removed cannot linger as a
 * menu entry that PATCHes a value the server now refuses.
 *
 * **A project's OWN state is what gets ticked, never its effective one.** The
 * menu writes `pm_projects.status` on this row; ticking an inherited value
 * would tell the user their department's pause is this project's own setting,
 * and the next click would write it as one — turning a derived fact into a
 * stored one, which is exactly what D-PM-26 exists to prevent.
 */
export function projectMenuItems(
  project: ProjectRow,
  handlers: ProjectMenuHandlers,
  ui?: ProjectMenuUi,
  /**
   * Which level this row occupies. It decides what the menu may offer:
   * a run state on a project/subproject, the space-scoped screens on a space.
   * Defaults to 'project' so an older caller keeps today's menu.
   */
  level: NodeLevel = "project"
): ProjectMenuItem[] {
  const current = ownState(project);
  const archived = Boolean(project.archived_at);
  const isSpace = level === "space";

  /**
   * Groups, joined by separators at the end.
   *
   * Assembled this way rather than by pushing a `sep` after each block because
   * every block here is conditional, and an inline separator after an empty
   * block draws a rule against nothing — which is what a subproject's menu
   * (no create options, no space screens) would have shown.
   */
  const groups: ProjectMenuItem[][] = [];

  // Rename leads, because it is the only entry here that edits the project
  // rather than filing or pausing it — and because until WS-27bg slice 2's
  // remainder there was NO project-editing affordance in the product at all
  // (one `patchProject` call site, and it wrote `status`). Offered on an
  // archived project too: filing a project does not make its name wrong, and
  // the endpoint has never refused the write.
  if (ui) {
    const edit: ProjectMenuItem[] = [
      {
        kind: "item",
        label: "Rename",
        icon: "PenLine",
        onSelect: ui.onBeginRename,
      },
    ];
    // Beside Rename, because both edit what the node IS rather than filing or
    // pausing it. A move is the second such act the product has.
    // WS-64 OP-3 — the personal root has nowhere to go: a private tree
    // cannot sit under a team node, and there is no "top level" for it.
    if (ui.onMove && !isPersonalRoot(project)) {
      edit.push({
        kind: "item",
        label: "Move to…",
        icon: "FolderInput",
        onSelect: ui.onMove,
      });
    }
    groups.push(edit);
  }

  // WS-64 OP-10 — beside Rename and Move, because it too changes what the
  // node IS. Only on a folder, and only where the server says yes: an
  // explicit `true`, unlike Delete, since a row without the flag came from a
  // read that did not ask the rule.
  if (handlers.onConvert && level === "folder" && project.can_convert === true) {
    const onConvert = handlers.onConvert;
    const convert: ProjectMenuItem = {
      kind: "item",
      label: "Convert to project",
      icon: "FolderKanban",
      onSelect: () => onConvert(project),
    };
    if (groups.length > 0) groups[groups.length - 1].push(convert);
    else groups.push([convert]);
  }

  // PJM-2 — who can see it, and who runs it. A reader opens it too.
  if (handlers.onShare && !project.personal && !isPersonalRoot(project)) {
    const onShare = handlers.onShare;
    const share: ProjectMenuItem = {
      kind: "item",
      label: "Share",
      icon: "Users",
      onSelect: () => onShare(project),
    };
    if (groups.length > 0) groups[groups.length - 1].push(share);
    else groups.push([share]);
  }

  // LOG-1 — who changed it. Not the "History" icon: Lifecycle policy has it.
  if (handlers.onHistory) {
    const onHistory = handlers.onHistory;
    const history: ProjectMenuItem = {
      kind: "item",
      label: HISTORY_LABEL,
      icon: "ScrollText",
      onSelect: () => onHistory(project),
    };
    if (groups.length > 0) groups[groups.length - 1].push(history);
    else groups.push([history]);
  }

  // TPL-1b — beside Rename and Move. It copies this project's shape, so it
  // sits with the entries that act on what the node IS, and only with the flag.
  if (
    handlers.onSaveAsTemplate &&
    (level === "project" || level === "subproject") &&
    !archived &&
    !isPersonalRoot(project)
  ) {
    const onSave = handlers.onSaveAsTemplate;
    const save: ProjectMenuItem = {
      kind: "item",
      label: "Save as template",
      icon: "LayoutTemplate",
      onSelect: () => onSave(project),
    };
    if (groups.length > 0) groups[groups.length - 1].push(save);
    else groups.push([save]);
  }

  // Create, from the same grammar the row's `+` button reads. A flat labelled
  // group rather than a flyout: `ContextMenu` has no submenus on purpose, and
  // "New folder" already names its own level, so a heading plus two items says
  // everything a flyout would.
  const options = ui?.onCreate ? (ui.createOptions ?? []) : [];
  if (ui?.onCreate && options.length > 0) {
    const create: ProjectMenuItem[] = [{ kind: "label", label: "Create" }];
    for (const option of options) {
      create.push({
        kind: "item",
        label: option.label,
        icon: option.kind === "folder" ? "Folder" : option.template ? "LayoutTemplate" : "Plus",
        onSelect: () => ui.onCreate?.(option),
      });
    }
    groups.push(create);
  }

  // Statuses, and then the screens that really ARE space-scoped.
  //
  // ⚠️ **This block gated all four on `isSpace`, and for statuses that premise
  // expired on 2026-09-06.** Migration 196 gave every project an
  // `owns_statuses` flag, so a subproject may keep its own lanes. The header
  // overflow menu and the command palette were both updated to act on the
  // SELECTED node. This menu was not — so the one place somebody naturally
  // right-clicks was the only door still enforcing the old rule, and the
  // feature was reachable from two of its three entrances (owner report,
  // 2026-09-16).
  //
  // Custom fields, tags and the lifecycle policy ARE still root-scoped, so
  // they keep the `isSpace` test. Only statuses moved.
  if (ui) {
    const scoped: ProjectMenuItem[] = [];
    if (isSpace && ui.onOpenSettings) {
      scoped.push({
        kind: "item",
        label: "Space settings",
        icon: "Settings",
        onSelect: ui.onOpenSettings,
      });
    }
    // Statuses lead the vocabularies, as they do in the header menu: theirs is
    // the one whose category half drives the roll-up, completion, and what
    // /tasks shows.
    //
    // ONE label on every level, deliberately. A row that inherits could say so
    // here, but `StatusSetControl` names the owner the moment the dialog
    // opens, and saying it twice in two vocabularies is how the two drift
    // apart. The menu offers the door; the dialog describes the room.
    if (hasStatusSet(level) && ui.onManageStatuses) {
      scoped.push({
        kind: "item",
        label: "Statuses",
        icon: "Columns3",
        onSelect: ui.onManageStatuses,
      });
    }
    // ⚠️ Offered on EVERY level, not just a space — and the set they open
    // is still the space's. Owner report, 2026-09-20: "we should also have a
    // space and place where we are editing the tags", from somebody who had
    // been right-clicking a SUBPROJECT. The screen existed and the door did
    // not, which is indistinguishable from the screen not existing.
    //
    // Gating it to spaces was reasoning from the data model: tags and custom
    // fields are ROOT-scoped (D-PM-16 — a project's vocabulary is org-wide
    // ∪ root-local, and a subproject has no set of its own), so a subproject
    // has nothing to manage. True, and beside the point: the member wants to
    // edit the tags they can see on this board, and that is the root's set.
    //
    // Same rule the statuses entry above states: the menu offers the door,
    // the dialog describes the room. `TagManager` and `FieldManager` are
    // titled with the project they opened for, so opening one from a
    // subproject names the space and the scope explains itself.
    if (ui.onManageFields) {
      scoped.push({
        kind: "item",
        label: "Custom fields",
        icon: "SlidersHorizontal",
        onSelect: ui.onManageFields,
      });
    }
    if (ui.onManageTags) {
      scoped.push({
        kind: "item",
        label: "Tags",
        icon: "Tag",
        onSelect: ui.onManageTags,
      });
    }
    if (isSpace && ui.onManageLifecycle) {
      scoped.push({
        kind: "item",
        label: "Lifecycle policy",
        icon: "History",
        onSelect: ui.onManageLifecycle,
      });
    }
    if (ui.onWorkStyle) {
      scoped.push({
        kind: "item",
        label: WORK_STYLE_LABEL,
        icon: "Workflow",
        onSelect: ui.onWorkStyle,
      });
    }
    // SF-7a: a space, a folder and a personal project take no repository. An
    // archived project keeps the entry, because its link can still be cleared.
    if (handlers.onGitHubRepo && takesRepo(level, project)) {
      const onRepo = handlers.onGitHubRepo;
      scoped.push({
        kind: "item",
        label: GITHUB_REPO_LABEL,
        icon: "GitBranch",
        onSelect: () => onRepo(project),
      });
    }
    if (scoped.length > 0) groups.push(scoped);
  }

  // Only a project or a subproject owns a run state (owner directive
  // 2026-08-31). A space summarises and a folder groups; neither DOES work.
  // The server refuses the write — this is the courtesy in front of it.
  if (hasRunState(level)) {
    const states: ProjectMenuItem[] = [{ kind: "label", label: "Run state" }];
    for (const state of PROJECT_STATE_ORDER) {
      const visual = PROJECT_STATES[state];
      states.push({
        kind: "item",
        label: visual.label,
        icon: visual.icon,
        runState: state,
        checked: state === current,
        // Re-selecting the current state is a no-op the caller can skip, but
        // the item stays offered: a menu that hides the state you are in makes
        // the list jump between openings and hides where you actually are.
        onSelect: () => handlers.onSetState(project, state),
      });
    }
    groups.push(states);
  }

  // WS-64 OP-3 — the personal root is not filed away; its Areas are.
  // Task 6484 — a row that a hidden space or project filed has no Unarchive:
  // the server refuses it, and the bar on the page says whom to ask.
  if (!isPersonalRoot(project) && !(archived && project.archived_root_hidden === true)) {
    groups.push(archiveItems(project, handlers, archived));
  }

  // LAST, and alone in its group, so a separator always stands between Delete
  // and the reversible act above it. Every other group here is conditional,
  // which is why this cannot be appended to the archive group and trusted to
  // look separated — on a folder's menu the two would have been adjacent.
  // WS-64 OP-8 — no Delete where the server says this member may not
  // delete the node (`can_delete`, D-OP-12). Only an explicit `false` hides it.
  if (handlers.onDelete && project.can_delete !== false) {
    const onDelete = handlers.onDelete;
    groups.push([
      {
        kind: "item",
        label: "Delete",
        icon: "Trash2",
        danger: true,
        onSelect: () => onDelete(project, level),
      },
    ]);
  }

  const items: ProjectMenuItem[] = [];
  for (const group of groups) {
    if (items.length > 0) items.push({ kind: "sep" });
    items.push(...group);
  }
  return items;
}

/**
 * WS-64 OP-3 (D-OP-2) — the caller's personal root: a node of the private
 * tree with no parent. The menu never offers it Move or Archive. Nothing on a
 * personal node offers a share or access item either, because this menu has
 * none to offer (`projectMenu.test.ts` fences it).
 */
function isPersonalRoot(project: ProjectRow): boolean {
  return project.personal === true && !project.parent_project_id;
}

/**
 * The other axis (D-PM-25): filing is not a run state, so it is not in the
 * state list. Exactly one of the two is ever offered — and it is offered on
 * folders too, because filing a grouping node files its subtree, which is
 * exactly what grouping is for.
 */
function archiveItems(
  project: ProjectRow,
  handlers: ProjectMenuHandlers,
  archived: boolean
): ProjectMenuItem[] {
  return [
    archived
      ? {
          kind: "item",
          label: "Unarchive",
          icon: "ArchiveRestore",
          onSelect: () => handlers.onUnarchive(project),
        }
      : {
          kind: "item",
          label: "Archive",
          icon: "Archive",
          onSelect: () => handlers.onArchive(project),
        },
  ];
}
