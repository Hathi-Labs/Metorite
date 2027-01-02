"use client";

/**
 * The "Danger zone" of one person: Suspend, Remove (or Revoke invite) and
 * Delete permanently (task 7049).
 *
 * Ishaan, 2026-12-29: "such destructive changes ... should be difficult to
 * reach ... Only when you open them, then you can go down and then remove."
 * So no row of the roster holds these acts. The person page draws this as its
 * last section, and it is closed until somebody opens it.
 *
 * - Suspend is the act that one click undoes, so it comes first.
 * - Delete permanently shows only for a person who is already removed.
 * - `rowActions` decides what shows, and nobody sees the section on their own
 *   page. That is a courtesy. The gateway refuses each act by itself.
 *
 * Fences: `memberDangerZone.live.test.tsx`, `e2e/member-danger-dialogs.spec.ts`, `lib/selfGuard.test.ts`,
 * `tests/unit/test_admin_member_offboarding.py` and
 * `tests/unit/test_admin_member_purge.py`.
 */

import { useEffect, useRef, useState, type ReactNode } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import CollapsibleSection from "@/components/ui/Collapsible";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import type { Member, PurgeResult } from "@/app/settings/members/types";
import { purgeConfirmed } from "./lib/confirmPurge";
import { DANGER_LINES, purgeAlternative, removeCopy, suspendCopy, type CopyPart } from "./lib/rosterView";
// D63 / H-49 slice 2. The WORDING is the policy, so it lives in a pure module
// with its own tests rather than inline in the dialog's JSX.
import { type SealPreview, describeHandover, describeSeal } from "./lib/sealPreview";
import { rowActions } from "./lib/selfGuard";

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
  // Task 7246: the member's phone on WhatsApp, and the nudges that they got.
  whatsapp_cards: "WhatsApp approval card",
  whatsapp_messages: "WhatsApp message record",
  whatsapp_links: "WhatsApp phone link",
  nudges: "assistant alert",
  nudge_signals: "assistant alert check",
  nudge_requests: "assistant alert request",
  // Task 7546: the member's own access in Knowledge and on shared artifacts. The
  // spaces, the pages and the artifacts stay.
  knowledge_grants: "Knowledge space access right",
  knowledge_spaces_owned: "Knowledge space ownership",
  knowledge_reviews: "page review role",
  artifact_shares: "shared artifact access right",
  artifact_stars: "artifact view record",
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
  // MCAP-6a: a machine that the member set to "Not in use".
  machine_marks: "machine set to Not in use",
  // MCAP-6c: the last outage of a machine, for its one notice.
  machine_outages: "machine outage",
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
  // Task 7546: a run that an assignment of the member started.
  agent_dispatch_runs: "assigned agent run",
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
  // WS-39 LOG-3 and LOG-4: a change of a shared project or task, in the change log. Private ones are not counted.
  project_changes: "shared project and task change",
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

export default function MemberDangerZone({
  member,
  viewerEmail,
  onChanged,
  onError,
  onDeleted,
}: {
  member: Member;
  /** The signed-in member's address, from `/auth/me`. */
  viewerEmail: string;
  /** Reads the person again. It runs after a refusal too. */
  onChanged: () => Promise<void>;
  /** The words of a refusal, or "" at the start of an act. */
  onError: (message: string) => void;
  /** The person is gone. The text says what was deleted and what stayed. */
  onDeleted: (summary: string) => void;
}) {
  const [asking, setAsking] = useState<"suspend" | "remove" | "purge" | null>(null);
  const actions = rowActions(viewerEmail, member);
  const url = `/api/admin/members/${encodeURIComponent(member.email)}`;
  const close = () => setAsking(null);

  /**
   * Send one act and answer the body, or null after a refusal.
   *
   * ⚠️ The refusal shows AFTER the new read. A refusal is almost always about
   * this person, so what the page shows is stale, and the read clears the error
   * line of the page. In the other order the admin never sees the refusal.
   */
  const act = async (path: string, init: RequestInit, failed: string) => {
    onError("");
    const res = await fetch(path, init).catch(() => null);
    const body = await res?.json().catch(() => ({}));
    if (res?.ok) return body ?? {};
    await onChanged();
    onError(body?.detail ?? failed);
    return null;
  };

  const suspendMember = async () => {
    const init = {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "suspended" }),
    };
    if (await act(url, init, "Could not suspend this member.")) await onChanged();
  };

  /** `DELETE /admin/members/{email}`: status `removed`, and every role goes. */
  const removeMember = async () => {
    if (await act(url, { method: "DELETE" }, "Could not remove this member.")) await onChanged();
  };

  /**
   * `DELETE /admin/members/{email}/purge` (N8). The gateway answers a count per
   * table, and the admin sees those counts. "ok" alone could not tell a purge
   * that removed a live token from one that matched nothing.
   */
  const purgeMember = async () => {
    const result = await act(`${url}/purge`, { method: "DELETE" }, "Could not delete this member.");
    if (result) onDeleted(summarisePurge(result as PurgeResult));
  };

  if (!actions.canSuspend && !actions.canRemove && !actions.canPurge) return null;

  return (
    <>
      <CollapsibleSection
        label="Danger zone"
        icon="AlertTriangle"
        heading="section"
        defaultOpen={false}
        className="mb-8 rounded-xl border border-destructive/30 px-3 py-2"
      >
        <div className="divide-y divide-border">
          {actions.canSuspend && (
            <DangerAct title="Suspend" line={DANGER_LINES.suspend} onClick={() => setAsking("suspend")} />
          )}
          {actions.canRemove && (
            <DangerAct
              title={actions.removeLabel}
              line={actions.removeLabel === "Revoke invite" ? DANGER_LINES.revoke : DANGER_LINES.remove}
              onClick={() => setAsking("remove")}
            />
          )}
          {actions.canPurge && (
            <DangerAct title="Delete permanently" line={DANGER_LINES.purge} onClick={() => setAsking("purge")} />
          )}
        </div>
      </CollapsibleSection>

      <ConfirmDialog
        open={asking === "suspend"}
        {...suspendCopy(member)}
        icon="UserMinus"
        // Enter twice on the act must not suspend.
        defaultFocus="cancel"
        onCancel={close}
        onConfirm={() => {
          close();
          void suspendMember();
        }}
      />
      {asking === "remove" && (
        <RemoveDialog
          member={member}
          onClose={close}
          onConfirm={async () => {
            close();
            await removeMember();
          }}
        />
      )}
      {asking === "purge" && (
        <PurgeDialog
          member={member}
          onClose={close}
          onConfirm={async () => {
            close();
            await purgeMember();
          }}
        />
      )}
    </>
  );
}

/** One act: its name, what it does and if it can be undone, and the button. */
function DangerAct({ title, line, onClick }: { title: string; line: string; onClick: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 py-3">
      <div className="min-w-48 flex-1">
        <div className="text-sm font-medium text-foreground">{title}</div>
        <p className="mt-0.5 text-xs text-muted-foreground">{line}</p>
      </div>
      <Button variant="destructive" size="sm" onClick={onClick}>
        {title}
      </Button>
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
 * The title of a danger dialog, on as many lines as it needs. `Modal` cuts a
 * title to one line, and a cut one lost the name and the word "permanently".
 */
function WholeTitle({ children }: { children: ReactNode }) {
  return <span className="block whitespace-normal [overflow-wrap:anywhere]">{children}</span>;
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
  const footer = useRef<HTMLDivElement>(null);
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
    <Modal
      open
      onClose={onClose}
      title={<WholeTitle>{copy.title}</WholeTitle>}
      icon="UserMinus"
      size="md"
      closeLabel="Cancel"
      // Enter twice on the act must not remove.
      initialFocus={() => footer.current?.querySelector<HTMLElement>("[data-cancel]") ?? true}
    >
      {/* A low screen scrolls the words, never the buttons. */}
      <div className="min-h-0 overflow-y-auto p-4">
        <p className="text-xs text-muted-foreground">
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

      </div>
      <div ref={footer} className="flex shrink-0 justify-end gap-2 border-t border-border px-4 py-3">
        <Button variant="secondary" onClick={onClose} data-cancel="">
          Cancel
        </Button>
        <Button
          variant="destructive"
          loading={busy}
          onClick={() => {
            setBusy(true);
            void onConfirm();
          }}
          disabled={busy}
        >
          {copy.confirm}
        </Button>
      </div>
    </Modal>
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
  const field = useRef<HTMLInputElement>(null);
  // The rule lives in `confirmPurge.ts` and is unit-tested there. Inline, it
  // was fenced only by a grep for the surrounding copy, and `= true` passed.
  const confirmed = purgeConfirmed(typed, member.email);
  const alternative = purgeAlternative(member);

  return (
    <Modal
      open
      onClose={onClose}
      title={<WholeTitle>Delete {member.display_name || member.email} permanently?</WholeTitle>}
      icon="Trash2"
      size="md"
      closeLabel="Cancel"
      initialFocus={field}
    >
      <div className="min-h-0 overflow-y-auto p-4">
        <p className="text-xs text-muted-foreground">
          This cannot be undone.{" "}
          <span className="font-mono text-foreground">{member.email}</span> stops
          existing as a member; there is no row left to re-activate.
        </p>

        <p className="mt-3 text-[11px] font-medium text-destructive">Deleted</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-muted-foreground">
          <li>Their member record, role grants and permission overrides</li>
          <li>Team and room memberships, and app access grants</li>
          <li>Access to Knowledge spaces that names them, also as owner or reviewer</li>
          <li>
            Connected accounts and their stored credentials — mailbox, WhatsApp
            number, task workspace. Everything mirrored from them goes with the
            account: the whole mailbox, the whole WhatsApp history, and every
            task and project that came from the task workspace.
          </li>
          <li>Their private chat sessions, and any sign-in request on record</li>
          <li>
            The phone that they linked to WhatsApp, their WhatsApp messages with
            the assistant, and the alerts that it sent them
          </li>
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
        <Input
          type="text"
          ref={field}
          aria-label={`Type ${member.email} to confirm`}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          className="w-full"
        />

      </div>
      <div className="flex shrink-0 justify-end gap-2 border-t border-border px-4 py-3">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant="destructive"
          loading={busy}
          onClick={() => {
            setBusy(true);
            void onConfirm();
          }}
          disabled={busy || !confirmed}
        >
          Delete permanently
        </Button>
      </div>
    </Modal>
  );
}
