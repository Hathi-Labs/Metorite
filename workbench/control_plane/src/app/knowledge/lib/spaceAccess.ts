// ── "Who can see" a space (WS-61 KB-2r1, task 836) ─────────────────────────
//
// Pure. The words and the grants mapping of the panel in Space settings. The
// gateway is the judge: `GET /knowledge/spaces/{id}/grants` answers only for
// a manager of the space, and `PUT` checks each subject again. This module
// only says what a draft means, and shapes the body of a save.
//
// The grant subjects are the one grammar of D12: `org`, `group:<slug>`, or an
// email address (`acb_auth.permissions.normalize_grant_subject`). This module
// writes no second grammar. It reads the prefix `group:` and the `@`, and
// nothing else.

import type { PickOption } from "@/lib/subjectPicker";

import type { Space, SpaceLevel } from "./types";

/** One grant as the gateway stores it. */
export interface SpaceGrant {
  subject: string;
  level: SpaceLevel;
  /** False when the group or the person no longer exists in the org. */
  known?: boolean;
}

/** The answer of `GET /knowledge/spaces/{id}/grants`. */
export interface SpaceAccessRead {
  space_id: string;
  grants: SpaceGrant[];
  groups: { slug: string; display_name: string }[];
  members: { email: string; display_name: string }[];
  org_name: string | null;
  owner_email: string | null;
  /** True only for a holder of `knowledge:manage`, who may change `org`. */
  can_change_org: boolean;
}

/** What the panel holds. A group by its slug, a person by the email. */
export interface AccessDraft {
  org: SpaceLevel | null;
  groups: Record<string, SpaceLevel>;
  people: Record<string, SpaceLevel>;
}

/** The levels, from least to most. */
export const LEVELS: readonly SpaceLevel[] = ["read", "write", "manage"];

/** The words of a level in a sentence. */
export const LEVEL_VERB: Record<SpaceLevel, string> = {
  read: "can read",
  write: "can edit",
  manage: "can manage",
};

/** The words of a level in a control. */
export const LEVEL_LABEL: Record<SpaceLevel, string> = {
  read: "Can read",
  write: "Can edit",
  manage: "Can manage",
};

/** The value of the Everyone control for no `org` grant. */
export const NO_ORG = "none";

export const ACCESS_LOAD_FAILED = "Could not read who can see this space.";
export const ACCESS_SAVE_FAILED = "Could not save who can see this space. Try again.";
export const ACCESS_SAVED = "Saved. The new access applies now.";
export const ALWAYS_MANAGE = "The space owner and Knowledge admins can always manage it.";
export const ORG_LOCKED = "Only a Knowledge admin can change access for everyone.";
export const STALE_TEAM = "This team does not exist now";
export const STALE_PERSON = "Not an active member now";

/** True for a space that has a panel: a manager, and not a `me` space. */
export function hasAccessPanel(space: Pick<Space, "kind" | "level">): boolean {
  return space.kind !== "me" && space.level === "manage";
}

const isGroup = (subject: string) => subject.startsWith("group:");
const isPerson = (subject: string) => !isGroup(subject) && subject.includes("@");

/** The draft of a read: the grants as the gateway stores them. */
export function draftOf(read: Pick<SpaceAccessRead, "grants">): AccessDraft {
  const out: AccessDraft = { org: null, groups: {}, people: {} };
  for (const g of read.grants) {
    if (g.subject === "org") out.org = g.level;
    else if (isGroup(g.subject)) out.groups[g.subject.slice("group:".length)] = g.level;
    else if (isPerson(g.subject)) out.people[g.subject] = g.level;
  }
  return out;
}

/** The body of the PUT, in a fixed order: `org`, the groups, the people. */
export function grantsOf(draft: AccessDraft): { subject: string; level: SpaceLevel }[] {
  const out: { subject: string; level: SpaceLevel }[] = [];
  if (draft.org) out.push({ subject: "org", level: draft.org });
  for (const slug of Object.keys(draft.groups).sort()) {
    out.push({ subject: `group:${slug}`, level: draft.groups[slug] });
  }
  for (const email of Object.keys(draft.people).sort()) {
    out.push({ subject: email, level: draft.people[email] });
  }
  return out;
}

/** True when two drafts send the same grants. */
export function sameDraft(a: AccessDraft, b: AccessDraft): boolean {
  return JSON.stringify(grantsOf(a)) === JSON.stringify(grantsOf(b));
}

/** True when a save of *draft* takes away the `org` grant that *saved* has. */
export function removesOrg(saved: AccessDraft, draft: AccessDraft): boolean {
  return saved.org !== null && draft.org === null;
}

/** Add a subject at `read`, or take it away. */
export function toggleSubject(
  current: Record<string, SpaceLevel>,
  key: string,
): Record<string, SpaceLevel> {
  const next = { ...current };
  if (key in next) delete next[key];
  else next[key] = "read";
  return next;
}

/** The name of the org for a sentence. */
export function orgLabel(name: string | null | undefined): string {
  const clean = (name ?? "").trim();
  return clean ? `Everyone in ${clean}` : "Everyone in your organization";
}

/** "A", "A and B", "A, B and C". */
export function joinNames(names: readonly string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * The effect of a draft in plain words, one sentence for each level. For
 * example: "Everyone in Acme can read. Sales can edit." With no grant, the
 * sentence says that only the owner and the Knowledge admins see it.
 */
export function accessSummary(
  draft: AccessDraft,
  read: Pick<SpaceAccessRead, "groups" | "members" | "org_name">,
): string {
  const groupName = new Map(read.groups.map((g) => [g.slug.toLowerCase(), g.display_name || g.slug]));
  const personName = new Map(read.members.map((m) => [m.email, m.display_name || m.email]));
  const sentences: string[] = [];
  if (draft.org) sentences.push(`${orgLabel(read.org_name)} ${LEVEL_VERB[draft.org]}.`);
  for (const level of LEVELS) {
    const names = [
      ...Object.keys(draft.groups)
        .filter((slug) => draft.groups[slug] === level)
        .sort()
        .map((slug) => groupName.get(slug) ?? slug),
      ...Object.keys(draft.people)
        .filter((email) => draft.people[email] === level)
        .sort()
        .map((email) => personName.get(email) ?? email),
    ];
    if (names.length) sentences.push(`${joinNames(names)} ${LEVEL_VERB[level]}.`);
  }
  if (!sentences.length) {
    return "Only the space owner and Knowledge admins can see this space.";
  }
  return sentences.join(" ");
}

/**
 * The teams of the picker. A picked slug that the org no longer has stays as
 * a row, so the manager can keep it or remove it.
 */
export function teamOptions(read: Pick<SpaceAccessRead, "groups">, draft: AccessDraft): PickOption[] {
  const out: PickOption[] = read.groups.map((g) => ({
    value: g.slug.toLowerCase(),
    label: g.display_name || g.slug,
    hint: `group:${g.slug.toLowerCase()}`,
  }));
  const known = new Set(out.map((o) => o.value));
  const stale = Object.keys(draft.groups)
    .filter((slug) => !known.has(slug))
    .sort()
    .map((slug) => ({ value: slug, label: slug, hint: STALE_TEAM }));
  return [...stale, ...out];
}

/** The people of the picker, with the same rule for a picked address. */
export function peopleOptions(read: Pick<SpaceAccessRead, "members">, draft: AccessDraft): PickOption[] {
  const out: PickOption[] = read.members.map((m) => ({
    value: m.email,
    label: m.display_name || m.email,
    hint: m.display_name && m.display_name !== m.email ? m.email : "",
  }));
  const known = new Set(out.map((o) => o.value));
  const stale = Object.keys(draft.people)
    .filter((email) => !known.has(email))
    .sort()
    .map((email) => ({ value: email, label: email, hint: STALE_PERSON }));
  return [...stale, ...out];
}

/**
 * The levels a picked subject may take. A subject that no longer exists may
 * keep its stored level or go lower, never higher: the gateway refuses a
 * raise with 422 (`core.check_grant_subjects`).
 */
export function levelChoices(stored: SpaceLevel | undefined, stale: boolean): readonly SpaceLevel[] {
  if (!stale || !stored) return LEVELS;
  return LEVELS.slice(0, LEVELS.indexOf(stored) + 1);
}

/** The words of the confirm before a save that takes away `org`. */
export function removeOrgCopy(read: Pick<SpaceAccessRead, "org_name">, spaceName: string): {
  title: string;
  body: string;
  confirmLabel: string;
} {
  const who = orgLabel(read.org_name);
  return {
    title: `Remove access for everyone?`,
    body:
      `${who} loses access to "${spaceName}" and to each published page in it. ` +
      "Only the people and teams in this list, the space owner and Knowledge admins keep access. " +
      "You can give access to everyone again later.",
    confirmLabel: "Remove access for everyone",
  };
}

/**
 * The words of a refused read or save. The gateway's 422 and 403 words name
 * the subject and the reason, so they show as they are. A 404 means the
 * space is gone, or the member can no longer open it.
 */
export function accessError(status: number | null, message: string, fallback: string): string {
  if (status === 404) return "This space is gone, or you can no longer open it. Close this window.";
  if ((status === 422 || status === 403) && message.trim()) return message.trim();
  return fallback;
}
