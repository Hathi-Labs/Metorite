/**
 * What Mira answers in a linked group: the words and the choices of the page
 * (FO-71b part 5, `whatsapp_assistant_channel.md` §19.3).
 *
 * Who does what: an admin turns the answers on, names the team of the group,
 * picks what Mira may share, and says that the notice is in the group. The
 * server decides if Mira answers. This file only says it in plain words.
 */

import { personDisplayName } from "@/lib/personName";

import type { AnswerChoices, AnswerShare, GroupPerson, PeopleOfGroup } from "./api";
import { nameOf, type Person } from "./words";

/** The line of the group while the answers are on and Mira stays silent. */
export const SILENT_LINES = {
  waiting: "Mira is not answering here yet. She does not know everyone in this group.",
  paused: "Mira's answers are paused.",
  away: "Mira cannot answer now. The number of your company is not connected to WhatsApp. Select WhatsApp above the list of groups to connect it.",
  capped: "Mira gave many answers in a short time, so she is silent now. She starts again by herself within an hour.",
} as const;

export const NOTHING_SHARED: AnswerShare = { projects: [], records: {} };

/** The names of the kinds of record, in the order of the page. */
export const KINDS: ReadonlyArray<{ kind: string; label: string }> = [
  { kind: "deals", label: "Deals" },
  { kind: "leads", label: "Leads" },
  { kind: "contacts", label: "Contacts" },
  { kind: "organizations", label: "Companies" },
];

/**
 * The notice for the group. It promises nothing about what is shared now,
 * because an admin can change that later and the notice stays pinned.
 */
export function answersNotice(admin: Person): string {
  return (
    "Our AI, Mira, reads this group for the company, and now she can answer here. " +
    "If you work with us, tag Mira and ask your question. " +
    "She answers in this group, so everyone here sees the answer. " +
    "She uses what people said here, and work that we choose to share with this group. " +
    `Ask ${nameOf(admin)} if you have a question.`
  );
}

export function toggled(list: readonly string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

/** The record kinds with `kind` on or off. A new kind shares its name only. */
export function toggledKind(share: AnswerShare, kind: string): AnswerShare {
  const records = { ...share.records };
  if (kind in records) delete records[kind];
  else records[kind] = [];
  return { ...share, records };
}

/** What stays of `share` when the group goes to another team. */
export function withinChoices(share: AnswerShare, choices: AnswerChoices): AnswerShare {
  const open = new Set(choices.projects.map((p) => p.id));
  return {
    projects: share.projects.filter((id) => open.has(id)),
    records: choices.records ? share.records : {},
  };
}

/** What Mira uses, in one sentence. */
export function shareLine(share: AnswerShare): string {
  const kinds = KINDS.filter((k) => k.kind in share.records).map((k) => k.label.toLowerCase());
  const n = share.projects.length;
  const more = [...(n ? [`${n} ${n === 1 ? "project" : "projects"}`] : []), ...kinds];
  if (more.length === 0) return "Mira uses only what people said in this group.";
  const list = more.length === 1 ? more[0] : `${more.slice(0, -1).join(", ")} and ${more[more.length - 1]}`;
  return `Mira uses what people said in this group, and also: ${list}.`;
}

/** The pause in words, or null when nothing is paused. */
export function pauseLine(paused: { group: boolean; company: boolean }): string | null {
  if (paused.company) return "Mira's answers are paused in every group of your company.";
  return paused.group ? "Mira's answers are paused in this group." : null;
}

// ── The people ──────────────────────────────────────────────────────────────

const phoneOf = (person: GroupPerson) => (person.phone ? `+${person.phone.replace(/^\+/, "")}` : null);

/** The name in WhatsApp, or the phone. Never an id. */
export function personLabel(person: GroupPerson): string {
  return person.name?.trim() || phoneOf(person) || "Someone with no name and no phone";
}

/** The second line of a person: the phone, and who they are for us. */
export function personLine(person: GroupPerson): string {
  const phone = person.name?.trim() ? phoneOf(person) : null;
  const who = person.member
    ? `${personDisplayName(person.member_name, person.member)} in your company`
    : person.guest
      ? "Guest"
      : "Mira does not know this person";
  return phone ? `${phone} · ${who}` : who;
}

export const isUnknown = (person: GroupPerson) => !person.member && !person.guest;

/** The people whom the admin must look at come first. */
export function unknownFirst(people: readonly GroupPerson[]): GroupPerson[] {
  const rank = (p: GroupPerson) => (isUnknown(p) ? 0 : p.guest && !p.member ? 1 : 2);
  return [...people].sort((a, b) => rank(a) - rank(b));
}

/** Why Mira is silent, or what a guest changes. Null when nothing is wrong. */
export function peopleLine(group: PeopleOfGroup | undefined): { bad: boolean; words: string } | null {
  if (!group) return null;
  if (!group.known) {
    return { bad: true, words: "WhatsApp did not tell us who is in this group, so Mira stays silent. Check again." };
  }
  if (group.unmatched > 0) {
    const who = group.unmatched === 1 ? "1 person" : `${group.unmatched} people`;
    return { bad: true, words: `Mira does not know ${who} here, so she stays silent. Say who each one is.` };
  }
  if (group.people.some((p) => p.guest && !p.member)) {
    return { bad: false, words: "A guest is in this group, so Mira shares no projects and no records here." };
  }
  return { bad: false, words: "Mira knows everyone in this group." };
}

export const REMOVE_LINE =
  "Should someone not be here? Open the group in WhatsApp, tap its name, tap the person, and choose Remove. Then check again.";
