"use client";

/**
 * "WhatsApp for the team", above the roster on the Members tab (WS-59 WN-6,
 * `proactive_reach.md` §20.7).
 *
 * An admin sees who linked a phone and invites the rest. The member links their own
 * phone and chooses yes or no. ⚠️ This section shows no phone number, no choice of a
 * member and no message, and the route sends none.
 *
 * It draws nothing for an org off `WHATSAPP_TEAM_INVITE_ORGS`, and for a reader
 * without the right to invite.
 */
import { useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { hasCapability } from "@/lib/access";
import { productName } from "@/lib/brand";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  INVITE_RIGHT,
  MAX_EMAILS,
  TEAM_PATH,
  fetchTeam,
  inviteTeam,
  members,
  stateOf,
  type TeamRead,
  type WhatsAppTeam as Team,
} from "./lib/whatsappTeam";

const BADGE = {
  linked: { tone: "success", label: "Linked" },
  invited: { tone: "info", label: "Invited" },
  free: { tone: "neutral", label: "Not linked" },
} as const;

/** The section itself, with no request in it. */
export function WhatsAppTeamCard({ team, busy, done, error, onInvite }: {
  team: Team;
  busy: boolean;
  done: string;
  error: string;
  onInvite: (emails: string[]) => void;
}) {
  const [asking, setAsking] = useState<string[] | null>(null);
  const rows = team.members.map((m) => ({ ...m, state: stateOf(m, team.again_days) }));
  const free = rows.filter((m) => m.state === "free").map((m) => m.email);
  const linked = rows.filter((m) => m.state === "linked").length;
  return (
    <section className="mb-4 rounded-lg border border-border bg-card p-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-60">
          <h2 className="text-sm font-semibold text-foreground">WhatsApp for the team</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {linked} of {members(rows.length)} linked a phone. Each member links their own, then says yes or no to
            messages.
          </p>
        </div>
        {team.open && free.length > 0 ? (
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => setAsking(free.slice(0, MAX_EMAILS))}>
            {free.length > MAX_EMAILS
              ? `Invite the next ${MAX_EMAILS}`
              : free.length === rows.length ? "Invite everyone" : `Invite the other ${free.length}`}
          </Button>
        ) : null}
      </div>
      {team.open ? null : (
        <p className="mt-2 text-xs text-muted-foreground">
          Members cannot link WhatsApp yet, so you cannot invite them. The WhatsApp chat must be on first, or your
          company number must be allowed to write to the team.
        </p>
      )}
      <CollapsibleSection label="Members" count={rows.length} defaultOpen={false} className="mt-2">
        <ul className="divide-y divide-border">
          {rows.map((m) => (
            <li key={m.email} className="flex items-center gap-3 py-2 text-xs">
              <span className="min-w-0 flex-1 break-words text-foreground">
                {m.display_name || m.email}
                {m.display_name ? <span className="block text-muted-foreground">{m.email}</span> : null}
              </span>
              <Badge size="xs" tone={BADGE[m.state].tone}>{BADGE[m.state].label}</Badge>
              {team.open && m.state === "free" ? (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  aria-label={`Invite ${m.display_name || m.email}`}
                  onClick={() => onInvite([m.email])}
                >
                  Invite
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      </CollapsibleSection>
      <p role="status" className="text-xs text-muted-foreground">
        {done ? <span className="mt-2 block">{done}</span> : null}
      </p>
      {error ? <p role="alert" className="mt-2 text-xs text-destructive">{error}</p> : null}
      <ConfirmDialog
        open={asking !== null}
        title={`Invite ${members(asking?.length ?? 0)} to WhatsApp?`}
        body={`Each one gets a row under "Needs you" in ${productName()} for ${team.again_days} days. No message goes to a phone.`}
        confirmLabel="Invite"
        confirmVariant="primary"
        icon="MessageCircle"
        onConfirm={() => {
          if (asking) onInvite(asking);
          setAsking(null);
        }}
        onCancel={() => setAsking(null)}
      />
    </section>
  );
}

/** The read failed. It is not the same as a flag that is off, so it says so. */
export function TeamFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <section className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card p-3">
      <p role="alert" className="text-xs text-destructive">Could not load who linked WhatsApp.</p>
      <Button size="sm" variant="secondary" onClick={onRetry}>Try again</Button>
    </section>
  );
}

export default function WhatsAppTeam() {
  const { access } = useAccess();
  const may = hasCapability(access, INVITE_RIGHT);
  return may ? <Loaded /> : null;
}

function Loaded() {
  const { data, error, refresh } = useCachedResource<TeamRead>(TEAM_PATH, fetchTeam);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ done?: string; error?: string }>({});
  if (!data) return data === undefined && error ? <TeamFailed onRetry={() => void refresh()} /> : null;
  const invite = async (emails: string[]) => {
    setBusy(true);
    setSaid({});
    setSaid(await inviteTeam(emails));
    setBusy(false);
  };
  return (
    <WhatsAppTeamCard
      team={data}
      busy={busy}
      done={said.done ?? ""}
      error={said.error ?? ""}
      onInvite={(emails) => void invite(emails)}
    />
  );
}
