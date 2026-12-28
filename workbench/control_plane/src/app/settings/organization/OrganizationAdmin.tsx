"use client";

/**
 * Organisation — the one admin destination for the company (D49).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §6.2 · LS-6 · LS-8.
 * Also: org_access_control.md §6 · colleague_onboarding.md §6 (Requests).
 *
 * Six tabs, one surface:
 *
 *   • **Members** — the roster. Invite, suspend, change roles, drill into one
 *     person's access (the per-person editor at `/settings/members/[email]` is
 *     where the interesting work happens; this is the list that gets you there).
 *   • **Requests** — people who signed in and found no account.
 *   • **Seats**    — who holds a paid seat and who is Unassigned (§6.2).
 *   • **Branding** — the company's own mark inside the product.
 *   • **Email**    — the Microsoft 365 pre-approval link, and how many members
 *     connected a mailbox (`email_app_master_plan.md` §10.4.3, EM-T3d).
 *   • **Usage**    — the counts of each member for the last 7 days
 *     (`launch_surface.md` §12, ORG-USAGE-1). It draws only for a holder of
 *     `admin:audit:read`, and only on a 200 answer of its read, so an org that
 *     `MEMBER_USAGE_ORGS` does not hold sees no tab.
 *
 * This was `/settings/members`, which now redirects here. The owner asked for
 * "Members & Roles, Seat assignments become tabs in Organisation"; ONE tab strip
 * is what that means, so the seat and branding surfaces join the strip this page
 * already had rather than a second strip nested inside a shell.
 *
 * ## The Requests tab is the other direction
 *
 * Until it existed this screen only showed people an admin had already thought
 * of; somebody arriving at the front door produced a log line nobody read. The
 * badge is the whole point — the owner is supposed to learn that a colleague is
 * locked out without being told.
 *
 * ## The roster knows who is reading it (N7)
 *
 * It used to not, so it drew **Suspend** on the viewer's own row like any
 * other — the one click that takes an owner out of the surface they would need
 * to undo it. `rowActions` (./lib/selfGuard) decides what a row may offer; the
 * refusal itself is the gateway's, and this is only a courtesy
 * (`lib/access.ts`).
 */

import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import FilterPills from "@/components/FilterPills";
import Tabs from "@/components/Tabs";
import { useAccess } from "@/components/AccessProvider";
import { useViewMode } from "@/components/ViewModeProvider";
import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { ShellJob } from "@/lib/shell/doJob";
import { rowActions } from "./lib/selfGuard";
import { purgeConfirmed } from "./lib/confirmPurge";
import {
  ROSTER_URL,
  emptyLine,
  purgeAlternative,
  removeCopy,
  rowsFor,
  splitRoster,
  type CopyPart,
} from "./lib/rosterView";
// D63 / H-49 slice 2. The WORDING is the policy, so it lives in a pure module
// with its own tests rather than inline in the dialog's JSX.
import {
  type SealPreview,
  describeHandover,
  describeSeal,
} from "./lib/sealPreview";
import BrandingTab from "./BrandingTab";
import EmailTab from "./EmailTab";
import SeatsTab from "./SeatsTab";
import UsageTab from "./UsageTab";
import { orgTabFromSearch } from "./lib/orgTab";
import {
  NOBODY_WAITS,
  fetchWaiting,
  waitingSince,
  waitingTitle,
  waitsFor,
  type SeatWaiting,
  WAITING_HOLD_MS,
} from "./lib/seatWaiting";
import { USAGE_CAPABILITY } from "./lib/usageTable";
import { useUsageReport } from "./lib/useUsageReport";
import { hasCapability } from "@/lib/access";
import type {
  AccessRequest,
  Member,
  PurgeResult,
  Role,
} from "@/app/settings/members/types";
import { AppTopBar } from "@/components/AppTopBar";
import InviteForm from "@/components/InviteForm";
import { inviteFill, NO_FILL, type InviteFill } from "@/components/inviteAddresses";

const STATUS_STYLES: Record<Member["status"], string> = {
  active: "text-success",
  invited: "text-warning",
  suspended: "text-destructive",
  removed: "text-muted-foreground",
};

/**
 * What each status means to the person on the other end of it.
 *
 * `invited` is the one that matters: `is_active` is `status === "active"`
 * exactly, so an invited colleague sees the identical dead-end screen as a
 * total stranger while this list renders them as though they were live. That
 * ambiguity is the 2026-08-04 incident (colleague_onboarding.md §6) — the row
 * has to say so.
 */
const STATUS_LABELS: Record<Member["status"], string> = {
  active: "active",
  invited: "invited — never signed in",
  suspended: "suspended",
  removed: "removed",
};

/**
 * Human wording for the gateway's purge count keys (`members._PURGE_DELETES` /
 * `_PURGE_KEEPS`).
 *
 * Unlabelled keys fall back to their own name with the underscores knocked
 * out, so a table added on the gateway shows up here — badly worded, but
 * visible — instead of disappearing from the report. Silence is the failure
 * mode that matters for an irreversible action.
 */
const PURGE_LABELS: Record<string, string> = {
  member_record: "member record",
  role_grants: "role grant",
  permission_overrides: "permission override",
  group_memberships: "team membership",
  // TC-2a: a team chat that an admin named the member for. The chat stays.
  team_chat_readers: "team chat read right",
  // FO-77: the phone in a WhatsApp group that an admin matched to the member.
  team_chat_matches: "WhatsApp group match",
  // SGN-7: the member waited for a seat.
  seat_waiting: "seat waiting record",
  usage_minutes: "module use record",
  usage_days: "daily use total",
  usage_push_marks: "sent use total",
  usage_push_members: "sent use record",
  room_participations: "room membership",
  app_grants: "app grant",
  app_tool_grants: "remembered tool approval",
  // H-375: a send that the member scheduled for later.
  scheduled_sends: "scheduled send",
  // WS-65: the member's own grants on a shared mailbox. The mailbox stays.
  mailbox_grants: "shared mailbox grant",
  // WS-64 PJM-6: the member's own access to a company project. The project stays.
  project_grants: "project access right",
  mailbox_member_prefs: "shared mailbox setting",
  email_accounts: "connected mailbox",
  whatsapp_accounts: "connected WhatsApp number",
  task_accounts: "connected task workspace",
  // WS-CO CO-11: the member's own row on a chat, the pin today.
  chat_member_rows: "personal chat setting",
  private_chat_sessions: "private chat session",
  sign_in_requests: "sign-in request",
  // WS-53 CRM-Q33: the member's own business rules of the CRM.
  crm_member_rules: "own CRM business rule",
  // WS-CRM CRM-M1: a Change history row that only the member reads.
  crm_private_changes: "private CRM change record",
  // Task 1570 (D175.5): a CRM saved view that only the member reads.
  crm_private_views: "private CRM saved view",
  // WS-61 KB-2f: the member's starred Knowledge pages.
  knowledge_favorites: "starred Knowledge page",
  // WS-66 RM-1: the member's private reminders, with their ledger.
  reminders: "private reminder",
  // WS-BRIEF BR-4: a brief or close-out of the member, with its claims.
  brief_runs: "daily brief",
  // WS-MDC CC-5a: the member's focus sessions, with their minutes.
  focus_sessions: "focus session",
  // SW-77a: the last health report of a box that the member connected.
  box_health: "machine health report",
  // CLD-3a: a cloud place that the member added, such as Claude cloud.
  cloud_places: "cloud place",
  member_actions: "act record",
  // Each label is a singular noun that takes a plain "s". The fence
  // `test_every_purge_count_has_a_label` holds the gateway's keys to this map.
  goal_records: "personal goal",
  calendar_entries: "calendar event",
  calendar_attendances: "event attendance",
  private_app_installs: "private app install",
  shared_app_installs: "shared app install",
  shared_private_app_installs: "privately shared app install",
  // WS-STU F1: the member's own AI Studio skills, with their versions.
  studio_skills: "AI Studio skill",
  // WS-63 PZ-9: the member's settings row, with the assistant profile.
  member_settings: "personal settings record",
  // WS-66 PN-1: a browser or Home Screen app that gets the member's pushes.
  push_devices: "notification device",
  audit_entries: "app audit entry",
  audit_events: "audit event",
  agent_runs: "agent run trace",
  shared_rooms: "shared room",
  apps: "app",
  workflows: "workflow",
  meetings: "meeting",
  // WS-61 KB-5a: an edit the assistant proposed for the member, kept.
  knowledge_proposals: "proposed Knowledge edit",
  // WS-55 SW-10a: a nudge or a recovery record of the member's agent run, kept.
  agent_run_strands: "stranded agent run record",
  // FORGE-3: a start order of an agent that the member gave, kept.
  agent_run_starts: "agent start order",
  // FORGE-W8: a mark that the member saw an ended agent run, kept.
  agent_run_seen: "seen agent run mark",
  // WS-39 SP-1: the member's review minutes in a started cycle's capacity snapshot, kept.
  cycle_capacity: "cycle capacity record",
  // The keys that came to the purge before its fence held them to this map.
  chat_card_rows: "approved chat card record",
  chat_join_rows: "chat join record",
  failure_event_rows: "tool failure record",
  studio_skill_runs: "AI Studio skill run",
  studio_private_views: "private AI Studio saved view",
  // WS-STU C23c: the member's favourite codes of a code list.
  studio_code_favourites: "favourite code",
  connection_asks: "connection request",
  chat_topics: "private chat topic",
  chat_pending_asks: "chat card question",
  studio_shared_views: "shared AI Studio saved view",
  studio_shared_skills: "shared AI Studio skill",
  crm_member_targets: "CRM target",
  // SBX-1a, SBX-4b1 and SBX-2: the member's tool gaps, tool runs and sandbox tokens.
  tool_gaps: "tool gap",
  user_tool_runs: "tool run",
  sandbox_capabilities: "sandbox run token",
};

function purgeLabel(key: string, n: number): string {
  const base = PURGE_LABELS[key] ?? key.replace(/_/g, " ");
  return `${n} ${base}${n === 1 ? "" : "s"}`;
}

/** `{a: 2, b: 0}` → `["2 as"]` — zero rows are not news. */
function purgeParts(counts: Record<string, number>): string[] {
  return Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([key, n]) => purgeLabel(key, n));
}

/**
 * One line an admin can read after the fact: what was destroyed, what stayed.
 *
 * Both halves, always — "3 sessions and 1 mailbox deleted" on its own reads
 * like the whole database went.
 */
function summarisePurge(result: PurgeResult): string {
  const gone = purgeParts(result.deleted);
  const stayed = purgeParts(result.kept);
  return (
    `${result.email} deleted permanently — ` +
    `${gone.length ? gone.join(", ") : "nothing"} removed; ` +
    `${stayed.length ? stayed.join(", ") : "nothing"} kept.`
  );
}

/** Absolute date + time; a knock at 16:21 yesterday is a fact, not "a while ago". */
function when(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function OrganizationAdmin() {
  const { access, refresh: refreshAccess } = useAccess();
  const [members, setMembers] = useState<Member[]>([]);
  /**
   * The people an admin removed (owner request, 2026-10-15). They come from
   * the same roster read, and `splitRoster` keeps them out of `members`, so
   * the Seats tab and every count read what they read before.
   */
  const [removed, setRemoved] = useState<Member[]>([]);
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  /** SGN-7: who waits for a seat. A failed read keeps the last answer. */
  const [seatWaiting, setSeatWaiting] = useState<SeatWaiting>(NOBODY_WAITS);
  /** True after the first waiting read settled, or after its limit. */
  const [waitingSettled, setWaitingSettled] = useState(false);
  const [roles, setRoles] = useState<Role[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  /**
   * The queue's own failure, kept apart from `error` so it can be shown
   * WITHOUT taking the roster down — and so it cannot be silent.
   *
   * A failed `/members/requests` used to fall back to `[]`, which renders as
   * "Nobody is waiting." That is indistinguishable from the working state, and
   * it is the exact failure this tab exists to fix: somebody is locked out and
   * the screen says everything is fine. If migration 143 has not been applied
   * the list route 500s, and nothing else on the page would notice.
   */
  const [queueError, setQueueError] = useState("");
  /**
   * A decision that SUCCEEDED but did not do what was literally asked —
   * today only "they were already an active member, so their roles were left
   * alone". Separate from `error` because nothing went wrong, and shown
   * because a 200 that quietly ignored the role picker is otherwise
   * indistinguishable from one that honoured it.
   */
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("members");
  // PAR-1: a link may name the tab (`?tab=seats`). The tab is read after the first
  // paint, so the server and the client draw the same first tab, and it is read again
  // each time the query changes: the chat moves a page that is already open with
  // `router.push`, which keeps this component mounted.
  const search = useSearchParams()?.toString() ?? "";
  useEffect(() => {
    const named = orgTabFromSearch(search);
    if (named) setTab(named);
  }, [search]);
  const [filter, setFilter] = useState("all");
  const [inviting, setInviting] = useState(false);
  // OB-5: what the chat filled in. It only starts the form, and the admin presses Invite.
  const [filled, setFilled] = useState<InviteFill>(NO_FILL);
  // While a send runs, the dialog neither closes nor starts again, so each result shows.
  const [inviteBusy, setInviteBusy] = useState(false);
  // After a send, the form holds its results. A job link waits until it closes.
  const [inviteSent, setInviteSent] = useState(false);
  const closeInvite = () => {
    setInviteBusy(false);
    setInviteSent(false);
    setInviting(false);
    setFilled(NO_FILL);
  };
  // ORG-USAGE-1: for a holder of `admin:audit:read` only, the page asks the
  // check of the report, and draws the Usage tab only on its 200 (§12.7). The
  // report itself reads only when the tab opens. A link to `?tab=usage` waits
  // on the check, and falls back to Members when no tab draws.
  const canReadUsage = hasCapability(access, USAGE_CAPABILITY);
  // ORG-USAGE-4b: `?start=&end=` names the range that the tab reads.
  const usage = useUsageReport(canReadUsage, tab === "usage", search);
  const shownTab =
    tab === "usage" && !usage.shown ? (usage.pending ? "usage" : "members") : tab;
  // The phone bar (MOB-12) holds Members, Requests and Invite. The page keeps
  // the other tabs in its strip, and the top Invite tool leaves. Invite hides
  // where the page hides it: above the branding, seats, email and usage tabs.
  const { isMobile } = useViewMode();
  const rosterTab = !(
    shownTab === "branding" ||
    shownTab === "seats" ||
    shownTab === "email" ||
    shownTab === "usage"
  );
  // A member who is not an admin sees the admin-only card, so no tab shows.
  const notAdmin = !access.is_admin && !loading;
  usePhoneBar({
    active: shownTab === "members" ? "org-members" : shownTab === "requests" ? "org-requests" : null,
    hide: notAdmin
      ? ["org-members", "org-requests", "org-invite"]
      : rosterTab ? [] : ["org-invite"],
    counts: { "org-requests": queueError ? 0 : requests.length },
  });
  useEffect(() => {
    const h = (e: Event) => {
      const t = (e as CustomEvent<string>).detail;
      if (t === "org-members") setTab("members");
      else if (t === "org-requests") setTab("requests");
      else if (t === "org-invite") setInviting(true);
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
  }, []);
  /**
   * The person an off-boarding is being confirmed for. Removal drops every
   * role assignment and is not a toggle — Activate does not undo it — so it
   * goes through a step that names them (N7 done-when 6).
   */
  const [removing, setRemoving] = useState<Member | null>(null);
  /**
   * The person a **permanent deletion** is being confirmed for (N8). Separate
   * state from `removing` on purpose: two destructive actions sharing one
   * "which member" slot is one refactor away from the dialog and the fetch
   * disagreeing about which one was clicked.
   */
  const [purging, setPurging] = useState<Member | null>(null);

  /**
   * Who is reading this screen. `/auth/me` returns it and the shell already
   * has it; the roster simply never asked, which is why it offered every
   * viewer the one action that locks them out of it.
   */
  const viewerEmail = access.email;

  /** The number of the newest waiting read. The answer of an older one is dropped. */
  const waitingRead = useRef(0);
  /**
   * SGN-7: the waiting list, read apart from the roster. It goes to the tenant
   * plane by its own route, so a slow or a failed read must not hold the
   * members back. `fetchWaiting` never throws.
   */
  const loadWaiting = useCallback(async () => {
    const mine = (waitingRead.current += 1);
    const answer = await fetchWaiting();
    if (answer && mine === waitingRead.current) setSeatWaiting(answer);
    setWaitingSettled(true);
  }, []);
  // The notice stands above the seat rows, and a row there can release a seat at
  // once. So those rows wait for the first answer, and never longer than this.
  useEffect(() => {
    const t = setTimeout(() => setWaitingSettled(true), WAITING_HOLD_MS);
    return () => clearTimeout(t);
  }, []);

  const load = useCallback(async () => {
    void loadWaiting();
    try {
      // The fetch goes first so no setState runs synchronously in the mount
      // effect — clearing the error afterwards is equivalent and avoids a
      // cascading render.
      const [m, r, q] = await Promise.all([
        fetch(ROSTER_URL, { cache: "no-store" }),
        fetch("/api/admin/roles", { cache: "no-store" }),
        fetch("/api/admin/members/requests", { cache: "no-store" }),
      ]);
      setError("");
      if (!m.ok) {
        const body = await m.json().catch(() => ({}));
        throw new Error(body.detail ?? `Failed to load members (${m.status})`);
      }
      const roster = splitRoster(await m.json());
      setMembers(roster.members);
      setRemoved(roster.removed);
      if (r.ok) setRoles(await r.json());
      // A deployment whose migration has not run yet still shows the roster —
      // the queue is additive and must never take the page down with it — but
      // it says so out loud rather than rendering an empty queue as calm.
      if (q.ok) {
        setRequests(await q.json());
        setQueueError("");
      } else {
        const body = await q.json().catch(() => ({}));
        setRequests([]);
        setQueueError(
          body.detail ??
            `The sign-in queue could not be loaded (${q.status}). Somebody may be locked out and not shown here.`
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load members.");
    } finally {
      setLoading(false);
    }
  }, [loadWaiting]);

  useEffect(() => {
    // Wrapped rather than called directly: the effect must not reach a
    // setState synchronously (react-hooks/set-state-in-effect), and `load` is
    // also invoked from refresh buttons, so it stays a useCallback.
    const run = async () => {
      await load();
    };
    void run();
  }, [load]);

  const counts = useMemo(
    () => ({
      all: members.length,
      active: members.filter((m) => m.status === "active").length,
      invited: members.filter((m) => m.status === "invited").length,
      suspended: members.filter((m) => m.status === "suspended").length,
      removed: removed.length,
    }),
    [members, removed]
  );

  const shown = useMemo(
    () => rowsFor(filter, members, removed),
    [members, removed, filter]
  );

  const setStatus = async (email: string, status: Member["status"]) => {
    setError("");
    const res = await fetch(`/api/admin/members/${encodeURIComponent(email)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.detail ?? "Could not update this member.");
      return;
    }
    await load();
    // The admin may have just changed their own access.
    await refreshAccess();
  };

  /**
   * Off-board somebody: `DELETE /admin/members/{email}` — status `removed`,
   * every role assignment dropped. The route has shipped since the roster
   * existed and had no caller in the product, so the only off-boarding this
   * screen could perform was Suspend.
   *
   * Two rules, both from the Requests tab's own history:
   *
   * 1. **The refusal is shown.** Hiding the control on the viewer's own row is
   *    a courtesy; the gateway's guard is the boundary, and a 409 that never
   *    reaches the screen looks exactly like a click that did nothing.
   * 2. **No early return.** A refusal is almost always ABOUT the row that was
   *    clicked — self, last owner, already off-boarded — so the row on screen
   *    is the stale thing. `load()` runs on every response.
   */
  const removeMember = async (email: string) => {
    setError("");
    setNotice("");
    const res = await fetch(`/api/admin/members/${encodeURIComponent(email)}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.detail ?? "Could not remove this member.");
    }
    await load();
    await refreshAccess();
  };

  /**
   * Delete somebody permanently: `DELETE /admin/members/{email}/purge` (N8).
   *
   * The identity, every credential and access grant, and their private
   * sessions are destroyed in one transaction; what they authored and the
   * audit trail are kept. The gateway answers with a count per table, and
   * **those counts are shown** — a purge that reports only "ok" leaves the
   * admin no way to tell one that removed a live OAuth token from one that
   * matched nothing.
   *
   * Same two rules as `removeMember`: the refusal is surfaced (the guard is
   * the server's), and there is no early return, because a refusal is about
   * the row that was clicked and that row is the stale one.
   */
  const purgeMember = async (email: string) => {
    setError("");
    setNotice("");
    const res = await fetch(
      `/api/admin/members/${encodeURIComponent(email)}/purge`,
      { method: "DELETE" }
    );
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body.detail ?? "Could not delete this member.");
    } else {
      setNotice(summarisePurge(body as PurgeResult));
    }
    await load();
    await refreshAccess();
  };

  /**
   * Approve (provisions + activates in one action) or deny a knock.
   *
   * Two rules here, both about the queue never showing a state the server has
   * already corrected:
   *
   * 1. **No early return.** A refusal is almost always ABOUT the row that was
   *    clicked — already decided, suspended, off-boarded, or decided by
   *    another admin mid-flight — so the row on screen is exactly the thing
   *    that is stale. `load()` runs on every response, 200 or 409.
   * 2. **A 200 can still carry news.** Approving over somebody who is already
   *    an active member deliberately leaves their roles alone, so the role
   *    picker's selection was ignored. The gateway says so in `detail`; if the
   *    page swallowed it, that 200 would look identical to one that applied
   *    the choice.
   */
  const decide = async (
    email: string,
    decision: "approve" | "deny",
    roleSlug?: string
  ) => {
    setError("");
    setNotice("");
    const res = await fetch(
      `/api/admin/members/requests/${encodeURIComponent(email)}/${decision}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body:
          decision === "approve"
            ? JSON.stringify({ roles: roleSlug ? [roleSlug] : [] })
            : undefined,
      }
    );
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body.detail ?? `Could not ${decision} this request.`);
    } else if (body.detail) {
      setNotice(body.detail);
    }
    // Decided rows leave the tab; an approval also adds a member; and a
    // refusal means this row is not what the tab thinks it is.
    await load();
  };

  if (!access.is_admin && !loading) {
    return (
      <div className="flex h-full items-center justify-center p-8">
        <div className="max-w-sm rounded-xl border border-border bg-card p-8 text-center">
          <Icon name="ShieldOff" size={20} className="mx-auto mb-3 text-muted-foreground" />
          <h1 className="text-base font-semibold text-foreground">
            Organisation is admin-only
          </h1>
          <p className="mt-2 text-xs text-muted-foreground">
            You need the <code className="font-mono">admin:members:read</code>{" "}
            permission to manage the organization roster.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* NS-2: the command bar's "Invite a member" opens the invite dialog on
          the Members tab, once the roles it offers have loaded. Only an admin
          reaches this far, and the gateway authorizes the invite itself. */}
      <ShellJob
        id="invite"
        ready={access.is_admin && !loading && !inviteSent}
        onOpen={(f) => {
          setTab("members");
          setFilled(inviteFill(f.emails, f.name));
          setInviting(true);
        }}
      />
      {/* The app's title bar (owner, 2026-10-10). It replaced a
          SettingsHeader: the pane has no back link, so the bar carries the
          name, the scope line and the roster's controls. */}
      <AppTopBar
        title="Organisation"
        subtitle={
          <>
            {access.organization?.display_name ?? "Organization"} ·{" "}
            {counts.active} active of {counts.all}
          </>
        }
        tools={
          /* Roster controls, on the roster tabs only. Teams/Roles/Invite make
             no sense above the branding form, and an Invite button that is
             always there is one an admin eventually clicks on the wrong
             screen. */
          !rosterTab ? null : (
            <>
              <Button
                variant="ghost"
                size="icon-sm"
                icon="RefreshCw"
                onClick={() => void load()}
                title="Refresh"
                aria-label="Refresh"
              />
              <Link
                href="/settings/groups"
                className="rounded-lg border border-border px-2.5 py-1 text-xs text-muted-foreground tech-transition hover:border-primary/30 hover:text-foreground"
              >
                Teams
              </Link>
              <Link
                href="/settings/roles"
                className="rounded-lg border border-border px-2.5 py-1 text-xs text-muted-foreground tech-transition hover:border-primary/30 hover:text-foreground"
              >
                Roles
              </Link>
              {/* SW-31b: the written rules for agents (Settings → Agents). */}
              <Link
                href="/settings/agents"
                className="rounded-lg border border-border px-2.5 py-1 text-xs text-muted-foreground tech-transition hover:border-primary/30 hover:text-foreground"
              >
                Agents
              </Link>
              {/* PKG-17c-2: the org default of the Home layout. */}
              <Link
                href="/settings/layout"
                className="rounded-lg border border-border px-2.5 py-1 text-xs text-muted-foreground tech-transition hover:border-primary/30 hover:text-foreground"
              >
                Home layout
              </Link>
              {!isMobile && (
                <Button size="sm" icon="Plus" onClick={() => setInviting(true)}>
                  Invite
                </Button>
              )}
            </>
          )
        }
      />

      <Tabs
        variant="underline"
        activeTab={shownTab}
        onTabChange={setTab}
        tabs={[
          {
            id: "members",
            label: "Members & roles",
            icon: "Users",
            count: counts.all,
          },
          {
            id: "seats",
            label: "Seat assignments",
            icon: "UserCheck",
            count: seatWaiting.count || undefined,
            note: seatWaiting.count
              ? waitingTitle(seatWaiting.count)
              : "Who holds a paid seat, and who is unassigned",
          },
          {
            id: "branding",
            label: "Branding",
            icon: "Building2",
            note: "Your logo, as every member sees it",
          },
          {
            id: "requests",
            label: "Requests",
            icon: "DoorOpen",
            // Only badged when there is something to answer — a permanent "0"
            // is the kind of chrome people stop reading. When the queue failed
            // to load there is no honest count, so the tooltip says so rather
            // than letting an absent badge read as "nobody is waiting".
            count: queueError ? undefined : requests.length || undefined,
            note: queueError || "People who signed in and found no account",
          },
          {
            id: "email",
            label: "Email",
            icon: "Mail",
            note: "Approve Microsoft 365 for all members, and see how many connected a mailbox",
          },
          // ORG-USAGE-1: only on a 200 answer of the usage check (§12.7).
          ...(usage.shown
            ? [
                {
                  id: "usage",
                  label: "Usage",
                  icon: "Activity",
                  note: "The counts of each member for the last 7 days",
                },
              ]
            : []),
        ].filter((t) => !(isMobile && (t.id === "members" || t.id === "requests")))}
      />

      {shownTab === "members" && (
        <div className="border-b border-border px-4 py-2.5 sm:px-6">
          <FilterPills
            items={[
              { id: "all", label: "All", count: counts.all },
              { id: "active", label: "Active", count: counts.active },
              { id: "invited", label: "Invited", count: counts.invited },
              { id: "suspended", label: "Suspended", count: counts.suspended },
              { id: "removed", label: "Removed", count: counts.removed },
            ]}
            activeId={filter}
            onChange={setFilter}
          />
        </div>
      )}

      {error && (
        <div className="mx-4 mt-3 flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive sm:mx-6">
          <span className="flex-1">{error}</span>
          <button onClick={() => setError("")} aria-label="Dismiss">
            <Icon name="X" size={13} />
          </button>
        </div>
      )}

      {notice && (
        <div className="mx-4 mt-3 flex items-start gap-2 rounded-lg border border-border bg-secondary px-3 py-2 text-xs text-muted-foreground sm:mx-6">
          <span className="flex-1">{notice}</span>
          <button onClick={() => setNotice("")} aria-label="Dismiss">
            <Icon name="X" size={13} />
          </button>
        </div>
      )}

      {/* Non-blocking, and deliberately NOT dismissible: the roster below is
          fine, but the queue is not, and an owner who dismisses this goes back
          to a screen that says nobody is locked out. It clears when a reload
          succeeds. */}
      {queueError && (
        <div className="mx-4 mt-3 flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-warning sm:mx-6">
          <Icon name="AlertTriangle" size={13} className="mt-0.5 shrink-0" />
          <span className="flex-1">
            {queueError} The roster below is unaffected.
          </span>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6">
        {shownTab === "branding" ? (
          <BrandingTab />
        ) : shownTab === "email" ? (
          // Its own reads, so it does not wait on the roster below.
          <EmailTab />
        ) : shownTab === "usage" ? (
          // Its own read, so it does not wait on the roster below.
          <UsageTab
            // A read of a link drops the dates that the admin typed.
            key={usage.linkRead}
            report={usage.report}
            loading={usage.loading}
            error={usage.error}
            onRefresh={usage.refresh}
            range={usage.range}
            rangeError={usage.rangeError}
            onRange={usage.setRange}
            serverToday={usage.serverToday}
          />
        ) : shownTab === "seats" ? (
          // The seat tab reads the ROSTER (`members`) this page already loaded,
          // so the two tabs cannot show different people, and refetches it after
          // a write via `load` — an assign that changed nothing visible would be
          // indistinguishable from one that failed silently.
          <SeatsTab
            members={members}
            loading={loading || !waitingSettled}
            onChanged={load}
            waiting={seatWaiting}
            onOpenMembers={() => {
              setFilter("all");
              setTab("members");
            }}
          />
        ) : loading ? (
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Icon name="Loader2" size={14} className="animate-spin" /> Loading members…
          </div>
        ) : shownTab === "requests" ? (
          <RequestsTab
            requests={requests}
            roles={roles}
            onDecide={decide}
            failed={Boolean(queueError)}
          />
        ) : shown.length === 0 ? (
          <p className="text-xs text-muted-foreground">{emptyLine(filter)}</p>
        ) : (
          <div className="flex flex-col gap-2">
            {shown.map((m) => (
              <MemberRow
                key={m.email}
                member={m}
                waitsForSeat={waitsFor(seatWaiting, m.email)}
                waitsSince={waitingSince(seatWaiting, m.email)}
                roles={roles}
                viewerEmail={viewerEmail}
                setStatus={setStatus}
                onRemove={setRemoving}
                onPurge={setPurging}
              />
            ))}
          </div>
        )}
      </div>

      {inviting && (
        <InviteDialog
          key={`${filled.text}|${filled.name}`}
          roles={roles}
          fill={filled}
          busy={inviteBusy}
          onBusy={(busy) => {
            setInviteBusy(busy);
            if (busy) setInviteSent(true);
          }}
          onClose={closeInvite}
          onDone={async (keepOpen) => {
            if (!keepOpen) closeInvite();
            await load();
          }}
        />
      )}

      {removing && (
        <RemoveDialog
          member={removing}
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            const target = removing;
            setRemoving(null);
            await removeMember(target.email);
          }}
        />
      )}

      {purging && (
        <PurgeDialog
          member={purging}
          onClose={() => setPurging(null)}
          onConfirm={async () => {
            const target = purging;
            setPurging(null);
            await purgeMember(target.email);
          }}
        />
      )}
    </div>
  );
}

/**
 * One person on the roster.
 *
 * It is its own component so the destructive controls have exactly one place
 * to live, and so `rowActions` is consulted once per row rather than being
 * re-derived beside each button. The viewer's own row shows **This is you**
 * where Suspend and Remove would be: the server refuses either anyway
 * (`_common.assert_not_self_lockout`), and offering a button whose only
 * outcome is a 409 is worse than not offering it.
 */
function MemberRow({
  member,
  waitsForSeat,
  waitsSince,
  roles,
  viewerEmail,
  setStatus,
  onRemove,
  onPurge,
}: {
  member: Member;
  /** SGN-7: this member signed in, and no seat was free for them. */
  waitsForSeat: boolean;
  /** The ISO time from which they wait, or "". */
  waitsSince: string;
  roles: Role[];
  /** The signed-in member's address, from `/auth/me`. */
  viewerEmail: string;
  setStatus: (email: string, status: Member["status"]) => Promise<void>;
  /** Opens the confirmation; the DELETE is fired from there, never here. */
  onRemove: (member: Member) => void;
  /** Likewise for the permanent one — this row never issues either request. */
  onPurge: (member: Member) => void;
}) {
  const actions = rowActions(viewerEmail, member);

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3 sm:p-4">
      <div className="min-w-0 flex-1">
        <Link
          href={`/settings/members/${encodeURIComponent(member.email)}`}
          className="truncate text-sm font-medium text-foreground hover:text-primary tech-transition"
        >
          {member.display_name || member.email}
        </Link>
        <div className="truncate text-[11px] text-muted-foreground">
          {member.email}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {member.roles.length === 0 ? (
          <span className="rounded-md bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
            no role
          </span>
        ) : (
          member.roles.map((r) => (
            <span
              key={r}
              className="rounded-md bg-secondary px-2 py-0.5 text-[10px] text-foreground"
            >
              {roles.find((x) => x.slug === r)?.display_name ?? r}
            </span>
          ))
        )}
      </div>

      <div className="flex items-center gap-1.5">
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            member.status === "active" && !waitsForSeat
              ? "bg-success"
              : member.status === "invited" || waitsForSeat
                ? "bg-warning"
                : "bg-muted"
          }`}
        />
        <span
          className={`text-[11px] ${waitsForSeat ? "text-warning" : STATUS_STYLES[member.status]}`}
          title={
            waitsForSeat
              ? "They signed in, and no seat on their plan was free."
              : member.status === "invited"
              ? "Their row exists but is not active — they still see the same dead-end screen as a stranger. Activate them."
              : undefined
          }
        >
          {/* "never signed in" is not true of a person who waits. */}
          {waitsForSeat ? "waits for a seat" : STATUS_LABELS[member.status]}
          {/* Its own line: on one line it pushes the name out of a phone row. */}
          {waitsForSeat && waitsSince ? (
            <>
              {" "}
              <span className="block text-[10px] text-muted-foreground">since {when(waitsSince)}</span>
            </>
          ) : null}
        </span>
      </div>

      {/* `flex-wrap` on the group and `whitespace-nowrap` on each control: at
          390px the group wraps as a whole, and no label breaks inside its
          own button (round 3). */}
      <div className="flex flex-wrap items-center gap-2">
        <Link
          href={`/settings/members/${encodeURIComponent(member.email)}`}
          className="whitespace-nowrap rounded-lg border border-border px-2.5 py-1.5 text-[11px] text-muted-foreground tech-transition hover:border-primary/30 hover:text-foreground glass:rounded-full glass:px-3"
        >
          Manage access
        </Link>
        {actions.isSelf && (
          <span
            className="whitespace-nowrap rounded-lg border border-dashed border-border px-2.5 py-1.5 text-[11px] text-muted-foreground glass:rounded-full glass:px-3"
            title="You cannot suspend or remove your own access. Another owner or admin can."
          >
            This is you
          </span>
        )}
        {actions.canActivate && (
          <Button variant="secondary" size="none" layout="" onClick={() => void setStatus(member.email, "active")} className="whitespace-nowrap px-2.5 py-1.5 text-[11px]">
            Activate
          </Button>
        )}
        {actions.canSuspend && (
          <Button variant="destructive" size="none" layout="" onClick={() => void setStatus(member.email, "suspended")} className="whitespace-nowrap px-2.5 py-1.5 text-[11px]">
            Suspend
          </Button>
        )}
        {actions.canRemove && (
          <button
            onClick={() => onRemove(member)}
            className="flex items-center gap-1 whitespace-nowrap rounded-lg border border-destructive/30 px-2.5 py-1.5 text-[11px] text-destructive tech-transition hover:bg-destructive/10 glass:rounded-full glass:px-3"
          >
            <Icon name="UserMinus" size={12} />
            {actions.removeLabel}
          </button>
        )}
        {/* Visually distinct from Remove on purpose: Remove is an outline, this
            is filled. They sit next to each other and only one of them can be
            undone. */}
        {actions.canPurge && (
          <button
            onClick={() => onPurge(member)}
            title="Delete this person and every credential and access grant they hold. Their work and the audit trail are kept."
            className="flex items-center gap-1 whitespace-nowrap rounded-lg bg-destructive px-2.5 py-1.5 text-[11px] font-medium text-destructive-foreground tech-transition hover:opacity-90 glass:rounded-full glass:bg-destructive/15 glass:px-3 glass:text-destructive glass:hover:bg-destructive/25 glass:hover:opacity-100"
          >
            <Icon name="Trash2" size={12} />
            Delete permanently
          </button>
        )}
      </div>
    </div>
  );
}

/**
 * One sentence from `rosterView`, in parts. A part with `em` names a control
 * on the screen, and it gets the `text-foreground` emphasis. The words stay
 * in `rosterView`, and this only draws them.
 */
function CopyLine({ parts }: { parts: CopyPart[] }) {
  return (
    <>
      {parts.map((part, i) =>
        part.em ? (
          <span key={i} className="text-foreground">
            {part.text}
          </span>
        ) : (
          <span key={i}>{part.text}</span>
        )
      )}
    </>
  );
}

/**
 * Confirm an off-boarding, by name.
 *
 * Remove is not the loud version of Suspend: it drops every role assignment
 * and the way back is a fresh invite plus an activation, not a click on this
 * screen. Suspend is the reversible one, and the copy says so — an admin who
 * wanted the reversible act should be able to notice before, not after.
 *
 * For an invited person the same request revokes the invite, and the dialog
 * says that instead (owner request, 2026-10-15). `removeCopy` holds both sets
 * of words, and its test is the fence.
 */
function RemoveDialog({
  member,
  onClose,
  onConfirm,
}: {
  member: Member;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  /**
   * D63's last requirement (H-49 slice 2): **the dialog must state the split
   * in numbers BEFORE the click** — *"14 tasks — 3 handed over, 11 sealed,
   * not deleted; later access is recorded"*. A policy nobody is told about at
   * the moment it applies is one they discover by being surprised.
   *
   * ⚠️ `undefined` is "still asking" and `null` is "asked, and there is
   * nothing to say". They are kept apart because the button's copy differs:
   * removing somebody mid-fetch must not claim their tree is empty.
   */
  const [seal, setSeal] = useState<SealPreview | null | undefined>(undefined);
  // An invited person never signed in, so the copy is about the invitation
  // and there is no workspace to seal (`rosterView.removeCopy`).
  const copy = removeCopy(member);

  useEffect(() => {
    // No seal preview for an invite: nobody signed in, so nothing is sealed,
    // and "Checking what their personal workspace holds…" would be untrue.
    if (!copy.showSeal) return;
    let alive = true;
    // A READ. It seals nothing, so an admin who opens this dialog and cancels
    // has changed nothing — which is what makes showing it before the click
    // safe rather than a commitment.
    fetch(`/api/admin/members/${encodeURIComponent(member.email)}/seal-preview`)
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => alive && setSeal(body))
      // The preview is a courtesy; the removal is the act. A failed preview
      // must not block an off-boarding an admin has decided on, so this
      // degrades to "no numbers" rather than to a broken dialog.
      .catch(() => alive && setSeal(null));
    return () => {
      alive = false;
    };
  }, [member.email, copy.showSeal]);

  const sealLine = copy.showSeal ? describeSeal(seal ?? null) : null;
  const handoverLine = copy.showSeal ? describeHandover(seal ?? null) : null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />
      <div className="relative w-full max-w-md rounded-xl border border-border bg-card p-5 shadow-2xl">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Icon name="UserMinus" size={15} className="text-destructive" />
          {copy.title}
        </h2>
        <p className="mt-2 text-xs text-muted-foreground">
          <span className="font-mono text-foreground">{member.email}</span>{" "}
          {copy.effect}
        </p>
        <p className="mt-2 text-xs text-muted-foreground">
          <CopyLine parts={copy.after} />
        </p>

        {/*
          D63, stated where the decision is taken. `soft`+`text` rather than a
          destructive tone on purpose: sealing is not damage, it is the
          workspace closing, and the sentence's own job is to say that nothing
          is deleted.
        */}
        {copy.showSeal && seal === undefined && (
          <p className="mt-3 text-xs text-muted-foreground">
            Checking what their personal workspace holds…
          </p>
        )}
        {sealLine && (
          <div className="mt-3 rounded-lg border border-border bg-muted/40 p-3">
            <p className="flex items-start gap-1.5 text-xs text-foreground">
              <Icon name="Lock" size={13} className="mt-0.5 shrink-0" />
              <span>{sealLine}</span>
            </p>
            {handoverLine && (
              <p className="mt-1 pl-[18px] text-[11px] text-muted-foreground">
                {handoverLine}
              </p>
            )}
          </div>
        )}

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-lg border border-border px-4 py-2 text-sm text-muted-foreground tech-transition hover:text-foreground"
          >
            Cancel
          </button>
          <button
            onClick={() => {
              setBusy(true);
              void onConfirm();
            }}
            disabled={busy}
            className="flex items-center gap-1.5 rounded-lg bg-destructive px-4 py-2 text-sm font-medium text-destructive-foreground tech-transition hover:opacity-90 disabled:opacity-50"
          >
            {busy && <Icon name="Loader2" size={14} className="animate-spin" />}
            {copy.confirm}
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * Confirm a **permanent deletion**, by name, and say what it costs (N8).
 *
 * "Are you sure?" is not informed consent for an irreversible act. Two rules
 * shaped this copy:
 *
 * 1. **Both halves are named.** The deleted list alone reads as though the
 *    whole database goes; the kept list is what makes the rest clickable, and
 *    the audit trail is the item an admin most needs to know survives.
 * 2. **The expensive items are named specifically**, not folded into "their
 *    data". A connected mailbox takes everything synced from it, because the
 *    schema cascades — an admin who did not expect that should find out here,
 *    not from the count afterwards.
 *
 * The address has to be typed. It is the one action on this screen with no way
 * back, and it sits next to a button (Remove) that looks similar and is
 * reversible.
 */
function PurgeDialog({
  member,
  onClose,
  onConfirm,
}: {
  member: Member;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState("");
  // The rule lives in `confirmPurge.ts` and is unit-tested there. Inline, it
  // was fenced only by a grep for the surrounding copy, and `= true` passed.
  const confirmed = purgeConfirmed(typed, member.email);
  const alternative = purgeAlternative(member);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />
      <div className="relative w-full max-w-md rounded-xl border border-destructive/40 bg-card p-5 shadow-2xl">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Icon name="Trash2" size={15} className="text-destructive" />
          Delete {member.display_name || member.email} permanently?
        </h2>
        <p className="mt-2 text-xs text-muted-foreground">
          This cannot be undone.{" "}
          <span className="font-mono text-foreground">{member.email}</span> stops
          existing as a member; there is no row left to re-activate.
        </p>

        <p className="mt-3 text-[11px] font-medium text-destructive">Deleted</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-muted-foreground">
          <li>Their member record, role grants and permission overrides</li>
          <li>Team and room memberships, and app access grants</li>
          <li>
            Connected accounts and their stored credentials — mailbox, WhatsApp
            number, task workspace. Everything mirrored from them goes with the
            account: the whole mailbox, the whole WhatsApp history, and every
            task and project that came from the task workspace.
          </li>
          <li>Their private chat sessions, and any sign-in request on record</li>
          <li>
            Their personal settings, their record of module use, and what the
            assistant remembered about them
          </li>
        </ul>

        <p className="mt-3 text-[11px] font-medium text-success">Kept</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-muted-foreground">
          <li>
            The audit trail — every entry naming them stays, deliberately. An
            audit log that disappears with the person is not an audit log.
          </li>
          <li>Apps, workflows and meetings they authored</li>
          <li>
            Tasks and projects they created <em>here</em> — the ones synced
            from a connected task workspace are listed above, because they go
            with it
          </li>
          <li>
            Shared rooms they started, so other participants keep the transcript
          </li>
        </ul>

        {/* The line names a control the row really has: Remove, Revoke
            invite, or none for a removed person (`rosterView.purgeAlternative`). */}
        <p className="mt-3 text-xs text-muted-foreground">
          <CopyLine parts={alternative} />
        </p>

        <label className="mt-4 mb-1 block text-[11px] font-medium text-muted-foreground">
          Type <span className="font-mono text-foreground">{member.email}</span>{" "}
          to confirm
        </label>
        <input
          autoFocus
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-destructive/50"
        />

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-lg border border-border px-4 py-2 text-sm text-muted-foreground tech-transition hover:text-foreground"
          >
            Cancel
          </button>
          <button
            onClick={() => {
              setBusy(true);
              void onConfirm();
            }}
            disabled={busy || !confirmed}
            className="flex items-center gap-1.5 rounded-lg bg-destructive px-4 py-2 text-sm font-medium text-destructive-foreground tech-transition hover:opacity-90 disabled:opacity-50"
          >
            {busy && <Icon name="Loader2" size={14} className="animate-spin" />}
            Delete permanently
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * The Requests tab — everyone who authenticated and found no account.
 *
 * Approve provisions them AND activates them in one action: an approval is the
 * decision to let somebody in, and they are already at the door. Leaving them
 * `invited` here would re-create the two-click trap this whole tab exists to
 * close (colleague_onboarding.md §6 done-when 7).
 */
function RequestsTab({
  requests,
  roles,
  onDecide,
  failed,
}: {
  requests: AccessRequest[];
  roles: Role[];
  onDecide: (
    email: string,
    decision: "approve" | "deny",
    roleSlug?: string
  ) => Promise<void>;
  /** The queue could not be loaded — an empty list means nothing here. */
  failed: boolean;
}) {
  // "Nobody is waiting" is a claim about the queue, and it may only be made
  // when the queue actually answered. Saying it after a failed fetch is the
  // same silence this tab was built to end.
  if (failed) {
    return (
      <div className="rounded-xl border border-dashed border-warning/40 p-8 text-center">
        <Icon name="AlertTriangle" size={18} className="mx-auto mb-2 text-warning" />
        <p className="text-xs text-muted-foreground">
          The sign-in queue is unavailable, so this list is not the truth.
          People may be locked out without appearing here. Retry with Refresh;
          if it persists, check that migration 143 has been applied.
        </p>
      </div>
    );
  }

  if (requests.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border p-8 text-center">
        <Icon name="DoorOpen" size={18} className="mx-auto mb-2 text-muted-foreground" />
        <p className="text-xs text-muted-foreground">
          Nobody is waiting. Anyone who signs in without an account shows up
          here — you do not have to be told.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {requests.map((r) => (
        <RequestRow key={r.email} request={r} roles={roles} onDecide={onDecide} />
      ))}
    </div>
  );
}

function RequestRow({
  request,
  roles,
  onDecide,
}: {
  request: AccessRequest;
  roles: Role[];
  onDecide: (
    email: string,
    decision: "approve" | "deny",
    roleSlug?: string
  ) => Promise<void>;
}) {
  const [role, setRole] = useState("member");
  const [busy, setBusy] = useState(false);
  const assignable = roles.filter((r) => r.slug !== "agent_service");

  const act = async (decision: "approve" | "deny") => {
    setBusy(true);
    try {
      await onDecide(request.email, decision, role);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3 sm:p-4">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-sm font-medium text-foreground">
            {request.display_name || request.email}
          </span>
          {/* Approve provisions them `active` immediately, so this chip is the
              last point at which "not one of us" is visible. The tenant pin
              bounds who can AUTHENTICATE, not who works here — a B2B guest is
              a directory member like anybody else. */}
          {request.is_external && (
            <span
              className="flex shrink-0 items-center gap-1 rounded-md bg-warning/10 px-1.5 py-0.5 text-[10px] text-warning"
              title="Outside the company sign-in domain. Guests invited into the directory can sign in too — check who this is before approving."
            >
              <Icon name="AlertTriangle" size={10} />
              outside the company domain
            </span>
          )}
        </div>
        <div className="truncate text-[11px] text-muted-foreground">
          {request.email}
        </div>
        <div className="mt-1 text-[11px] text-muted-foreground">
          First tried {when(request.first_seen_at)} · last{" "}
          {when(request.last_seen_at)}
        </div>
      </div>

      <span
        className={`rounded-md px-2 py-0.5 text-[10px] ${
          request.attempt_count > 5
            ? "bg-warning/10 text-warning"
            : "bg-secondary text-muted-foreground"
        }`}
        title="How many times they have tried to sign in"
      >
        {request.attempt_count}{" "}
        {request.attempt_count === 1 ? "attempt" : "attempts"}
      </span>

      <select
        value={role}
        onChange={(e) => setRole(e.target.value)}
        aria-label={`Role for ${request.email}`}
        className="rounded-lg border border-border bg-background px-2 py-1.5 text-[11px] text-foreground outline-none focus:border-primary/50"
      >
        {assignable.map((r) => (
          <option key={r.slug} value={r.slug}>
            {r.display_name}
          </option>
        ))}
      </select>

      <div className="flex items-center gap-2">
        <Button size="none" layout="flex items-center" onClick={() => void act("approve")} disabled={busy} className="gap-1.5 px-2.5 py-1.5 text-[11px]">
          {busy ? (
            <Icon name="Loader2" size={12} className="animate-spin" />
          ) : (
            <Icon name="Check" size={12} />
          )}
          Approve
        </Button>
        <Button variant="destructive" size="none" layout="" onClick={() => void act("deny")} disabled={busy} className="px-2.5 py-1.5 text-[11px]">
          Deny
        </Button>
      </div>
    </div>
  );
}

/**
 * Invite a member (`launch_surface.md` §6.3). The dialog is the frame. The form
 * is the shared `InviteForm`, which the Get started card draws as well (OB-1c).
 */
function InviteDialog({
  roles,
  fill,
  busy,
  onBusy,
  onClose,
  onDone,
}: {
  roles: Role[];
  fill: InviteFill;
  /** A send runs. The frame waits, as the form's own Close does. */
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onClose: () => void;
  onDone: (keepOpen: boolean) => Promise<void>;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/60" onClick={busy ? undefined : onClose} />
      <div className="relative max-h-full w-full max-w-md overflow-y-auto rounded-xl border border-border bg-card p-5 shadow-2xl">
        <div className="mb-4 flex items-start justify-between">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Icon name="UserPlus" size={15} /> Invite a member
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">
              They get an email with a button that opens the sign-in page. They
              sign in with the same address you enter here.
            </p>
          </div>
          <button
            onClick={onClose}
            disabled={busy}
            className="rounded-lg p-1 text-muted-foreground hover:bg-secondary disabled:opacity-50"
            aria-label="Close"
          >
            <Icon name="X" size={15} />
          </button>
        </div>
        <InviteForm
          roles={roles}
          multi={fill.many}
          initialText={fill.text}
          initialName={fill.name}
          aiFilled={fill.text !== "" || fill.name !== ""}
          onBusy={onBusy}
          // With many addresses, a refused one stays on the form for the admin to read.
          onSent={({ clean }) => onDone(fill.many && !clean)}
          onClose={onClose}
        />
      </div>
    </div>
  );
}
