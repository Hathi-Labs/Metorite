/**
 * Projects · the members of a project (WS-64 PJM-2, D-OP-18).
 *
 * Spec: `project-docs/specs/one_projects_app.md` §9g.3 rules 6 and 7.
 *
 * The words and the rules of the Share button and the Members dialog. Pure, so
 * a test reads each sentence. The server decides who is a member and who may
 * change it (`GET /nodes/{id}/members`). This file computes no right.
 *
 * Fence: `projectMembers.test.ts`.
 */

export type MemberRole = "member" | "admin";

/** The project above that gives an access. Hidden: the reader cannot see it. */
export interface MemberSource {
  id: string | null;
  name: string | null;
  hidden: boolean;
}

export interface ProjectMember {
  /** Null when this row does not change here: a project above, or a lead. */
  grant_id: string | null;
  subject: string;
  kind: "person" | "group";
  name: string | null;
  role: MemberRole;
  lead: boolean;
  you: boolean;
  active: boolean;
  /** The active people of a group. */
  people: number | null;
  source: MemberSource | null;
  /** The reader loses sight of the project when this grant goes. */
  last_sight?: boolean;
  /** The reader is no longer a project admin when this grant goes. */
  last_admin?: boolean;
}

/** `GET /nodes/{id}/members`. With members off, `members_on` is the only key. */
export interface MembersRead {
  members_on: boolean;
  personal?: boolean;
  company?: string;
  rows?: ProjectMember[];
  /** PJM-3 — my own role, or null when I only see the project. */
  my_role?: MemberRole | null;
  open_here?: string | null;
  /** The reader loses sight of the project when it is for members only. */
  open_last_sight?: boolean;
  open_above?: MemberSource | null;
  may_write?: boolean;
  refusal?: string;
  admins?: { address: string; name: string | null }[];
}

export const ROLE_OPTIONS: { value: MemberRole; label: string; hint: string }[] = [
  { value: "member", label: "Member", hint: "Works on every task" },
  { value: "admin", label: "Project admin", hint: "Also adds people" },
];

export const roleLabel = (role: MemberRole): string =>
  role === "admin" ? "Project admin" : "Member";

/** Is the Share button drawn? Never on a personal project (D-OP-2). */
export const canShare = (read: MembersRead | null): boolean =>
  Boolean(read?.members_on) && !read?.personal;

export const memberName = (m: Pick<ProjectMember, "name" | "subject">): string =>
  m.name?.trim() || m.subject.replace(/^group:/, "");

/** The muted line under a name: the address, or the size of a group. */
export function memberHint(m: ProjectMember): string {
  if (m.kind === "group") return m.people === 1 ? "1 person" : `${m.people ?? 0} people`;
  return m.active ? m.subject : `${m.subject} · cannot sign in`;
}

/**
 * Can this row change here? The lead is an admin by the lead, so a new role or
 * a Remove changes nothing for them. Another lead is chosen in the project.
 */
export const canChange = (read: MembersRead, m: ProjectMember): boolean =>
  Boolean(read.may_write) && m.grant_id !== null && !m.lead;

/** Can the reader leave with this row? It is their own grant on this project.
 *  The lead stays a project admin by the lead, so the lead has no Leave. */
export const canLeave = (m: ProjectMember): boolean =>
  m.you && !m.lead && m.kind === "person" && m.grant_id !== null;

/** Can the reader join? The project is open to everyone, and they are not in it. */
export const canJoin = (read: MembersRead): boolean =>
  read.my_role === null && Boolean(read.open_here || read.open_above);

export interface MemberSection {
  key: string;
  /** Null for the members of the project itself. */
  title: string | null;
  rows: ProjectMember[];
}

/** The members of this project first, then one section for each project above. */
export function memberSections(rows: readonly ProjectMember[]): MemberSection[] {
  const out: MemberSection[] = [];
  for (const row of rows) {
    const key = row.source === null ? "here" : row.source.id ?? "hidden";
    let section = out.find((s) => s.key === key);
    if (!section) {
      section = {
        key,
        title:
          row.source === null
            ? null
            : row.source.hidden
              ? "From a space you cannot see"
              : `From ${row.source.name}`,
        rows: [],
      };
      out.push(section);
    }
    section.rows.push(row);
  }
  return out.sort((a, b) => Number(b.key === "here") - Number(a.key === "here"));
}

/** Each subject once. A person can have a row here and a row from above. */
function eachOnce(rows: readonly ProjectMember[]): ProjectMember[] {
  const seen = new Set<string>();
  return rows.filter((r) => {
    const key = r.subject.toLowerCase();
    return seen.has(key) ? false : Boolean(seen.add(key));
  });
}

/** The faces of the Share button: the people, the admins first. */
export function shareFaces(rows: readonly ProjectMember[], max = 3): ProjectMember[] {
  const people = rows
    .filter((r) => r.kind === "person" && r.active)
    .sort((a, b) => Number(b.role === "admin") - Number(a.role === "admin"));
  return eachOnce(people).slice(0, max);
}

/** The name of the Share button for a screen reader and a tooltip. */
export function shareLabel(read: MembersRead): string {
  const rows = eachOnce(read.rows ?? []);
  const people = rows.filter((r) => r.kind === "person").length;
  const groups = rows.length - people;
  const said = [
    people ? `${people} ${people === 1 ? "person" : "people"}` : "",
    groups ? `${groups} ${groups === 1 ? "group" : "groups"}` : "",
  ].filter(Boolean);
  return said.length ? `Share: ${said.join(" and ")}` : "Share: no members yet";
}

/** Who can see the project: the two choices of the dialog. */
export const audienceOf = (read: MembersRead): "members" | "company" =>
  read.open_here || read.open_above ? "company" : "members";

export const everyoneLabel = (read: MembersRead): string =>
  `Everyone at ${read.company ?? "your company"}`;

/** Why "Only members" is not a choice here, or null. */
export function openAboveNote(read: MembersRead): string | null {
  const above = read.open_above;
  if (!above) return null;
  return above.hidden
    ? "A space you cannot see is open to everyone, so this project is too."
    : `${above.name} is open to everyone, so this project is too. Change it there.`;
}

/** "Ask Asha Rao or Ravi Kumar." Three names at most, never a permission. */
export function askLine(read: MembersRead): string {
  const names = (read.admins ?? []).map((a) => a.name?.trim() || a.address);
  if (names.length === 0) return "Ask an organization admin.";
  const shown = names.slice(0, 3);
  const last = shown.pop() as string;
  return shown.length ? `Ask ${shown.join(", ")} or ${last}.` : `Ask ${last}.`;
}

/** The line of a reader who cannot change the members. */
export const readOnlyNote = (read: MembersRead): string =>
  `${read.refusal || "Only a project admin can add or remove people."} ${askLine(read)}`;

/** The words of a question that the dialog asks before a write. */
export interface AskFirst {
  title: string;
  body: string;
  confirmLabel: string;
  /** A person leaves or is taken out. Nothing is deleted, so no trash. */
  icon: "LogOut" | "Shield" | "Lock";
}

const LOSE_SIGHT = "You will no longer see this project. Only a project admin can add you again.";
const LOSE_ADMIN = "You will no longer be a project admin here. Another project admin can change it back.";

/** The question before a removal, or null when it takes nothing from the reader. */
export function askBeforeRemove(m: ProjectMember, projectName: string): AskFirst | null {
  if (!m.you && !m.last_sight && !m.last_admin) return null;
  return {
    title: m.you ? `Leave ${projectName}?` : `Remove ${memberName(m)}?`,
    body: m.last_sight
      ? LOSE_SIGHT
      : m.last_admin
        ? LOSE_ADMIN
        : "You will no longer be a member by name. You can still open it.",
    confirmLabel: m.you ? "Leave" : "Remove",
    icon: "LogOut",
  };
}

/** The question before a new role. Only giving up your own admin role asks. */
export function askBeforeRole(
  m: ProjectMember, role: MemberRole, projectName: string,
): AskFirst | null {
  if (role === "admin" || !m.last_admin) return null;
  return {
    title: `Stop being a project admin of ${projectName}?`,
    body: LOSE_ADMIN,
    confirmLabel: "Change the role",
    icon: "Shield",
  };
}

/** The question before "Only members", when only the company lets the reader in. */
export function askBeforeAudience(
  read: MembersRead, next: "members" | "company", projectName: string,
): AskFirst | null {
  if (next === "company" || !read.open_last_sight) return null;
  return {
    title: `Show ${projectName} to members only?`,
    body: `You are not a member of it. ${LOSE_SIGHT} Add yourself first to keep it.`,
    confirmLabel: "Only members",
    icon: "Lock",
  };
}
