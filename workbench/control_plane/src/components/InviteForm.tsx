"use client";

/**
 * The one invite form. `Settings → Organization` and the Get started card of
 * My Day both draw it (`OB-1c`, `onboarding.md` §8). A second invite form is a
 * defect, and `inviteForm.fence.test.ts` fails if one appears.
 *
 * The form holds the whole send: the call, the outcome arms and the words.
 * The seat rules and the words of each outcome stay in
 * `app/settings/organization/lib/inviteSeat.ts`, unchanged.
 *
 * Two modes. Settings sends ONE address with a display name. The card sends
 * one or more addresses from one field, with `multi`. Each address takes the
 * same call, one after the other, and gets its own result line.
 *
 * The invite assigns no seat (task 4255). Membership holds the Core seat.
 */
import { useEffect, useRef, useState } from "react";

import {
  afterInvite,
  describe as describeInvite,
  fromInviteFailure,
  memberExists,
  shouldStayOpen,
  type InviteOutcome,
} from "@/app/settings/organization/lib/inviteSeat";
import type { Role } from "@/app/settings/members/types";
import Button from "@/components/ui/Button";
import { Input, Select, Textarea } from "@/components/ui/Input";
import { emailPlaceholder } from "@/lib/brandText";

import Icon from "@/components/Icon";

import { addressHint, canSend, MAX_ADDRESSES, parseAddresses, resultTone, type ResultTone } from "./inviteAddresses";

/**
 * Each tone has its own border and fill. The text stays `text-foreground`,
 * because the warning token is a red-orange in the glass light theme and
 * would read as a refusal. An icon says the tone as well, so colour is not alone.
 */
const TONE: Record<ResultTone, { box: string; icon: string; name: string }> = {
  success: { box: "border-success/30 bg-success/10", icon: "Check", name: "Done" },
  warning: { box: "border-warning/40 bg-warning/10", icon: "AlertTriangle", name: "Needs you" },
  destructive: { box: "border-destructive/30 bg-destructive/10", icon: "X", name: "Refused" },
};

/** Used when the role list cannot load. The default role is always there. */
const FALLBACK_ROLES: Role[] = [
  { slug: "member", display_name: "Member", description: "", is_system: true, rank: 0, permissions: [], member_count: 0 },
];

/** One invite. It never throws: each fault becomes an outcome. */
async function sendInvite(email: string, displayName: string, role: string): Promise<InviteOutcome> {
  try {
    // WS-30 SC-2c (D50): `/api/admin/members/invite` SHADOWS the catch-all
    // for this one path. It forwards the identical gateway call and, on a
    // deployment configured for it, sends ONE notification email, reporting
    // the channel back as `email_channel` ("disabled" | "sent" | "failed").
    // A refusal is relayed verbatim, so the failure arm below is unchanged.
    const res = await fetch("/api/admin/members/invite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, display_name: displayName, roles: [role] }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      return fromInviteFailure(body.detail ?? "Invite failed.");
    }
    const inviteBody = (await res.json().catch(() => ({}))) as {
      email_channel?: "disabled" | "sent" | "failed";
    };
    return afterInvite(inviteBody.email_channel ?? "disabled");
  } catch (e) {
    return fromInviteFailure(e instanceof Error ? e.message : "Invite failed.");
  }
}

export interface InviteFormProps {
  /** The roles to pick from. When absent, the form reads them from `/api/admin/roles`. */
  roles?: Role[];
  /** One field for one or more addresses, no display name. The card uses it. */
  multi?: boolean;
  /** The address text to start with, such as the one the chat filled in (OB-5). */
  initialText?: string;
  /** The display name to start with. Only the form for one address reads it. */
  initialName?: string;
  /**
   * The chat or a link wrote the start text (OB-5). The form says so, takes no
   * focus from the page, and shows how many people the button invites.
   */
  aiFilled?: boolean;
  /** Tells the caller that a send runs, so its frame does not close the form. */
  onBusy?: (busy: boolean) => void;
  /** The label of the send button. */
  submitLabel?: string;
  /** The label of the close button. */
  closeLabel?: string;
  /** Keep the form open after a clean send, so the member reads the result. */
  stayOpen?: boolean;
  /**
   * At least one member now exists. The caller reads its list again. `clean`
   * is true when no result needs the member's eye: no refusal and no mail
   * that failed. A caller must not drop the form while `clean` is false.
   */
  onSent: (info: { clean: boolean }) => Promise<void> | void;
  /** Escape closes the form, but never while a send runs. The card sets it. */
  closeOnEscape?: boolean;
  /** The member closed the form, or a clean send ended it. */
  onClose: () => void;
}

export default function InviteForm({
  roles: given,
  multi = false,
  initialText = "",
  initialName = "",
  aiFilled = false,
  onBusy,
  submitLabel = "Invite",
  closeLabel = "Cancel",
  stayOpen = false,
  closeOnEscape = false,
  onSent,
  onClose,
}: InviteFormProps) {
  const [text, setText] = useState(initialText);
  const [displayName, setDisplayName] = useState(initialName);
  const [role, setRole] = useState("member");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<{ address: string; outcome: InviteOutcome }[]>([]);
  const [loaded, setLoaded] = useState<Role[] | null>(null);
  const resultRef = useRef<HTMLDivElement | null>(null);
  // `onSent` may close this form and open another before it ends. A form that
  // left the page must not close the new one, nor free its frame.
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  useEffect(() => {
    if (given) return;
    let live = true;
    void fetch("/api/admin/roles", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((list) => {
        if (live && Array.isArray(list)) setLoaded(list as Role[]);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [given]);

  const assignable = (given ?? loaded ?? FALLBACK_ROLES).filter((r) => r.slug !== "agent_service");

  // After a send, focus rests on the result, a stable place that the form keeps.
  useEffect(() => {
    if (results.length > 0) resultRef.current?.focus();
  }, [results]);

  const submit = async () => {
    setBusy(true);
    onBusy?.(true);
    setResults([]);
    const targets = multi ? parseAddresses(text).valid : [text.trim()];
    const done: { address: string; outcome: InviteOutcome }[] = [];
    try {
      // One after the other, so each seat check sees the member before it.
      for (const address of targets) {
        done.push({ address, outcome: await sendInvite(address, multi ? "" : displayName.trim(), role) });
      }
      setResults(done);
      const clean = done.every((d) => !shouldStayOpen(d.outcome));
      if (multi) {
        // Keep only the addresses that made no member, so a retry sends no repeat.
        const left = done.filter((d) => !memberExists(d.outcome)).map((d) => d.address);
        setText(left.join("\n"));
      }
      // Refresh the caller, so the new member appears.
      if (done.some((d) => memberExists(d.outcome))) {
        try {
          await onSent({ clean });
        } catch (e) {
          setResults([...done, { address: "", outcome: fromInviteFailure(e instanceof Error ? e.message : "Invite failed.") }]);
          return;
        }
      }
      if (!stayOpen && clean && live.current) onClose();
    } finally {
      setBusy(false);
      if (live.current) onBusy?.(false);
    }
  };

  const hint = multi ? addressHint(text) : "";
  const people = aiFilled && multi ? parseAddresses(text).valid.length : 0;
  // Each filled address is on its own line, and each line shows.
  const rows = aiFilled ? Math.min(MAX_ADDRESSES, Math.max(2, text.split("\n").length)) : 2;
  const label = "block text-[11px] font-medium text-muted-foreground";

  return (
    <div
      className="min-w-0"
      data-testid="invite-form"
      onKeyDown={(event) => {
        if (closeOnEscape && event.key === "Escape" && !busy) {
          event.stopPropagation();
          onClose();
        }
      }}
    >
      {/* navigation_shell.md §6.4 rule 2: a filled field says who filled it. */}
      {aiFilled ? (
        <p className="mb-3 flex items-center gap-1.5 text-xs text-muted-foreground" data-testid="invite-form-filled">
          <Icon name="Sparkles" size={13} className="shrink-0 text-primary" />
          Filled by AI. Check it before you press {submitLabel}.
        </p>
      ) : null}
      <label htmlFor="invite-form-email" className={`mb-1 ${label}`}>
        {multi ? "Work emails" : "Work email"}
      </label>
      {multi ? (
        <Textarea
          id="invite-form-email"
          autoFocus={!aiFilled}
          rows={rows}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={`${emailPlaceholder()}, …`}
          inputSize="lg"
          className="mb-1 w-full"
          aria-describedby="invite-form-hint"
        />
      ) : (
        <Input
          id="invite-form-email"
          autoFocus={!aiFilled}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={emailPlaceholder()}
          inputSize="lg"
          className="mb-3 w-full"
        />
      )}
      {multi ? (
        <p id="invite-form-hint" className={`mb-3 text-[11px] ${hint ? "text-destructive" : "text-muted-foreground"}`}>
          {hint || "Separate addresses with a comma, a space or a new line."}
        </p>
      ) : null}

      {multi ? null : (
        <>
          <label htmlFor="invite-form-name" className={`mb-1 ${label}`}>
            Display name (optional)
          </label>
          <Input
            id="invite-form-name"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            inputSize="lg"
            className="mb-3 w-full"
          />
        </>
      )}

      <label htmlFor="invite-form-role" className={`mb-1 ${label}`}>
        Role
      </label>
      <Select
        id="invite-form-role"
        value={role}
        onChange={(e) => setRole(e.target.value)}
        inputSize="lg"
        className="mb-2 w-full"
      >
        {assignable.map((r) => (
          <option key={r.slug} value={r.slug}>
            {r.display_name}
          </option>
        ))}
      </Select>
      <p className="mb-4 text-[11px] text-muted-foreground">
        {assignable.find((r) => r.slug === role)?.description ?? ""}
      </p>

      {/* One result line for each address. The copy names the outcome
          (`inviteSeat.ts`). A member that EXISTS is never reported in a way
          that reads as a failed invite, or an admin re-sends it. */}
      <div ref={resultRef} tabIndex={-1} role="status" className="outline-none focus-visible:ring-2 focus-visible:ring-ring" data-testid="invite-form-result">
        {results.map(({ address, outcome }) => (
          <p
            key={address || "sent-error"}
            data-tone={resultTone(outcome)}
            className={`mb-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs text-foreground ${TONE[resultTone(outcome)].box}`}
          >
            <Icon name={TONE[resultTone(outcome)].icon} size={14} className="mt-0.5 shrink-0" aria-label={TONE[resultTone(outcome)].name} role="img" />
            <span className="min-w-0">
            {/* A refusal does not name the address, so many addresses need it named. */}
            {multi && address && !memberExists(outcome) ? `${address}: ` : ""}
            {describeInvite(outcome, (multi ? "" : displayName.trim()) || address)}
            </span>
          </p>
        ))}
      </div>

      <div className="flex justify-end gap-2">
        {/* Close waits while a send runs, so no loop goes on unseen. */}
        <Button variant="secondary" size="lg" onClick={onClose} disabled={busy} data-testid="invite-form-close">
          {closeLabel}
        </Button>
        <Button
          size="lg"
          loading={busy}
          disabled={busy || !canSend(text, multi)}
          onClick={() => void submit()}
          data-testid="invite-form-send"
        >
          {people > 1 ? `${submitLabel} ${people} people` : submitLabel}
        </Button>
      </div>
    </div>
  );
}
