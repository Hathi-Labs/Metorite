"use client";

/**
 * Organisation — the one admin destination for the company (D49).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §6.2 · LS-6 · LS-8.
 * Also: org_access_control.md §6 · colleague_onboarding.md §6 (Requests).
 *
 * Seven tabs, one surface:
 *
 *   • **Members** — the roster. Invite, activate, drill into one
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
 *   • **Company details**: what a quote prints about the company
 *     (`organization_identity.md` §4a, OI-6a). It draws only for a holder of
 *     `admin:settings:manage`, and never for an org that
 *     `ORG_DOCUMENT_DETAILS_ORGS` does not hold.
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
 * `rowActions` (./lib/selfGuard) decides what a row may offer; the refusal
 * itself is the gateway's, and this is only a courtesy (`lib/access.ts`). The
 * danger acts are not on this page: see `MemberDangerZone.tsx`.
 */

import Badge from "@/components/ui/Badge";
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
import {
  JOINED_BY_DOMAIN_LABEL,
  ROSTER_URL,
  emptyLine,
  joinedByDomain,
  rowsFor,
  splitRoster,
} from "./lib/rosterView";
import BrandingTab from "./BrandingTab";
import CompanyDetailsTab from "./CompanyDetailsTab";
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
import { DETAILS_CAPABILITY, useDocumentDetails } from "./lib/useDocumentDetails";
import { useUsageReport } from "./lib/useUsageReport";
import { hasCapability } from "@/lib/access";
import { SkeletonRows } from "@/components/ui/Skeleton";
import type {
  AccessRequest,
  Member,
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
  /** The page is open for `WAITING_HOLD_MS`, so nothing waits on a slow read now. */
  const [holdOver, setHoldOver] = useState(false);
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
  // OI-6a: the same rule for the company details. The page holds the form, so a
  // look at another tab keeps what the admin typed. Its tab waits for the usage
  // check, so no tab moves, and never longer than the hold below.
  const details = useDocumentDetails(hasCapability(access, DETAILS_CAPABILITY));
  const shownTab =
    tab === "usage" && !usage.shown ? (usage.pending ? "usage" : "members")
    : tab === "company-details" && !details.shown ? (details.pending ? "company-details" : "members")
    : tab;
  // The phone bar (MOB-12) holds Members, Requests and Invite. The page keeps
  // the other tabs in its strip, and the top Invite tool leaves. Invite hides
  // where the page hides it: above the branding, seats, email, usage and
  // company details tabs.
  const { isMobile } = useViewMode();
  const rosterTab = !(
    shownTab === "branding" ||
    shownTab === "seats" ||
    shownTab === "email" ||
    shownTab === "usage" ||
    shownTab === "company-details"
  );
  // On a phone the strip is wider than the screen. The open tab comes into view,
  // also when a count or a tab arrives late and moves it.
  const tabStrip = useRef<HTMLDivElement>(null);
  const stripShape = [
    shownTab, usage.shown, details.shown, holdOver, members.length, seatWaiting.count, queueError ? 0 : requests.length,
  ].join();
  useEffect(() => {
    tabStrip.current
      ?.querySelector('[role="tab"][aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [stripShape]);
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
    const t = setTimeout(() => {
      setWaitingSettled(true);
      setHoldOver(true);
    }, WAITING_HOLD_MS);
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

      <div ref={tabStrip} className="contents">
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
            // OI-6a: last, and after the usage check, so no tab moves when it arrives.
            ...(details.shown && (!usage.pending || holdOver)
              ? [
                  {
                    id: "company-details",
                    label: "Company details",
                    icon: "FileText",
                    note: "What your quotes and proposals say about your company",
                  },
                ]
              : []),
          ].filter((t) => !(isMobile && (t.id === "members" || t.id === "requests")))}
        />
      </div>

      {shownTab === "members" && (
        <div className="border-b border-border glass:border-(color:--frame-line) px-4 py-2.5 sm:px-6">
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
        ) : shownTab === "company-details" ? (
          // Its own read, so it does not wait on the roster below.
          details.shown ? (
            <CompanyDetailsTab store={details.store} state={details.state} />
          ) : (
            <SkeletonRows count={6} label="Loading the company details" />
          )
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

    </div>
  );
}

/**
 * One person on the roster.
 *
 * ⚠️ A row holds NO danger act (Ishaan, 2026-12-29, task 7049). Suspend, Remove,
 * Revoke invite and Delete permanently are in the closed "Danger zone" at the
 * bottom of the person page (`MemberDangerZone.tsx`), behind "Manage access".
 * Activate stays, because it gives access. Fence: `memberDangerZone.live.test.tsx`.
 */
function MemberRow({
  member,
  waitsForSeat,
  waitsSince,
  roles,
  viewerEmail,
  setStatus,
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
}) {
  const actions = rowActions(viewerEmail, member);
  const byDomain = joinedByDomain(member);
  // Nobody invited a person who joined by domain, and that person did sign in.
  const joinsStill = byDomain && member.status === "invited";

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3 sm:p-4">
      {/* The mark is wide. On a phone the name then has its own line, or the
          mark cuts the address of the person whom the admin must judge. */}
      <div className={`min-w-0 flex-1${byDomain ? " basis-full sm:basis-0" : ""}`}>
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
        {byDomain && (
          <Badge tone="info" size="sm" title="They pressed Join with an address of the company mail domain.">
            {JOINED_BY_DOMAIN_LABEL}
          </Badge>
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
              : joinsStill
              ? "They pressed Join, and they are not in yet."
              : member.status === "invited"
              ? "Their row exists but is not active — they still see the same dead-end screen as a stranger. Activate them."
              : undefined
          }
        >
          {/* "never signed in" is not true of a person who waits. */}
          {waitsForSeat ? "waits for a seat" : joinsStill ? "not in yet" : STATUS_LABELS[member.status]}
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
          own button (round 3). On a phone the group has its own line, or a
          row with one button squeezes the name under its role (task 7049). */}
      <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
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
