"use client";

/**
 * AppRequestCard — the ONE card of an app request (WS-MCP MCP-P1b-1).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §19.5 ("The card") and
 * D4 and D8 of the MCP-P1b audit. An outside agent, or a Studio write, asks
 * the member to approve one change. This card shows the stored call, and the
 * member presses Approve or Decline. Nothing runs on an approve: the caller
 * spends the request later, once.
 *
 * One card for every caller. It takes a `request` prop, so the list "Waiting
 * for you" in Integrations, AI agents, the Studio door and the chat can each
 * mount it. It draws through `RollupCard` as `ConfirmationCard` does, with
 * the same title row, icon and button tones. It does not wrap
 * `ConfirmationCard`, because that card reads a chat event.
 *
 * The rules of D8, each held by `AppRequestCard.test.ts`:
 *
 * 1. **Show all or refuse.** Each value shows whole. The server refuses a
 *    call over 32 KiB of JSON, so the card never cuts one.
 * 2. **Server frame, agent values.** The title, the class line, the client
 *    and the expiry are the server's words. Each value of the call sits in
 *    one block under the mark "Text from the agent. Check it." It is a React
 *    text node, never inner HTML and never Markdown.
 * 3. **Text that other people wrote** is a value too, under the same mark.
 *
 * STU-FILE Q3 (slice 9, task 5777): a Studio write that attaches a file. The title says "Attach 1 file (PNG,
 * 2.1 MB)" in server words only. The name of each file is a value: one row under the mark, with the label of
 * its field (`card.files`). The card never shows a file id.
 *
 * BRAIN-8c (task 6612): a Studio app that changes a CRM deal or adds a project task. The gateway reads the names with
 * the access of the member (`card.change`), so the card shows the deal, the stage and the project by name, and the
 * old value beside the new one. Each of them is a value under the mark, never a part of the title.
 *
 * A new card ignores a click for `ARM_MS`, as the approval card of the chat
 * does, so the second click of a double click never decides a card that the
 * member did not see.
 */

import { useEffect, useState } from "react";

import CardFieldValue from "@/components/CardFieldValue";
import { ARM_MS } from "@/components/ConfirmationCard";
import Icon from "@/components/Icon";
import RollupCard, { RollupBody, RollupHeader } from "@/components/RollupCard";
import Badge, { type BadgeTone } from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CARD_FRAME_CLASS } from "@/components/ui/Collapsible";
import {
  ASKER_ICON,
  REQUEST_HINT,
  REQUEST_TITLE,
  askLine,
  askingAppRow,
  askerMark,
  canDecide,
  cardChange,
  changeRows,
  expiryText,
  payloadRows,
  NO_EFFECT_STATES,
  PROJECT_READERS_LINE,
  REFUSED_FILE_LINE,
  refusedFiles,
  stateWords,
  type AppRequest,
  type AppRequestDecision,
  type AppRequestState,
  type PayloadRow,
  type RequestAsker,
} from "@/lib/appRequest";
import { useMemberZone } from "@/lib/shell/memberZone";
import { snoozeZone } from "@/lib/shell/reminderBand";

const STATE_TONE: Record<AppRequestState, BadgeTone> = {
  awaiting: "primary",
  approved: "success",
  declined: "neutral",
  done: "success",
  refused: "warning",
  expired: "neutral",
  unknown: "warning",
};

/** BRAIN-8c. A text with more characters than this, or with a line break, stacks as "Was" and "Now". */
const LONG_VALUE = 48;
const isLong = (v: string) => v.length > LONG_VALUE || v.includes("\n");

/**
 * BRAIN-8c. The old value and the new value, in the pattern of `CardFieldValue`: the old value muted, an arrow, the
 * new value. A long text stacks. Both show whole, as text.
 */
function ChangeValues({ row }: { row: PayloadRow & { old: string } }) {
  if (isLong(row.old) || isLong(row.value)) {
    return (
      <span className="flex min-w-0 flex-col gap-1.5">
        <span className="text-muted-foreground">
          <span className="block text-[11px]">Was</span>
          <CardFieldValue value={row.old} fenced={false} />
        </span>
        <span>
          <span className="block text-[11px] text-muted-foreground">Now</span>
          <CardFieldValue value={row.value} fenced={false} />
        </span>
      </span>
    );
  }
  return (
    <span className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-1">
      <span className="min-w-0 break-words text-muted-foreground">{row.old}</span>
      <Icon name="ArrowRight" size={12} className="shrink-0 text-muted-foreground" aria-label="changes to" />
      <CardFieldValue value={row.value} fenced={false} />
    </span>
  );
}

export interface AppRequestCardProps {
  request: AppRequest;
  /** Approve or Decline. The parent sends the decision. */
  onDecide: (decision: AppRequestDecision) => void;
  /** The decision on its way, so its button shows the verb and a spinner. */
  busy?: AppRequestDecision | null;
  /** Why the last decision did not land. Approve and Decline try again. */
  error?: string | null;
  /**
   * One line beside the state of a decided request, such as what became of
   * the answer that the chat card sends (STU-B2c-2c). Server text never
   * goes here.
   */
  note?: string | null;
  /**
   * One control beside the state of a decided request (STU-B2c-2c fix round
   * 1): "Tell the assistant" on an approval that never ran. The caller owns
   * its guard.
   */
  act?: { label: string; icon: string; onClick: () => void } | null;
  /**
   * Who asks (STU-L1d D3). `app` gives the app's words, the Studio app icon and the app mark.
   * Only the cell of a screen passes it. Each other host keeps the default, `agent`.
   */
  asker?: RequestAsker;
  /** BRAIN-8c. The zone that a time shows in. Default: the saved zone of the member, else the zone of the browser. */
  zone?: string;
  /** The clock of the expiry, for a test. */
  now?: number;
}

/** The card, with no state of its own. `armed` is false for `ARM_MS`. */
export function AppRequestCardView({
  request,
  onDecide,
  busy = null,
  error = null,
  note = null,
  act = null,
  asker = "agent",
  zone,
  now = Date.now(),
  armed,
}: AppRequestCardProps & { armed: boolean }) {
  const open = canDecide(request, now);
  // A Studio card hides the stamp of its record (`if_match`): the spend checks it, and a member cannot act on it.
  // BRAIN-8c: a change of a CRM deal or a new task shows by name, with the old values, in place of the raw call.
  const change = cardChange(request);
  const rows = change ? [...askingAppRow(request), ...changeRows(change, zone)]
    : payloadRows(request.call, request.card.files, { version: request.source !== "studio" });
  // STU-FILE Q3 (verifier P2-B): a change that names a file of no upload of the member will be refused.
  const refused = refusedFiles(request);
  const hard = request.class === "C";
  // BRAIN-8c: only a screen of an app asks for a core write, so its values are text of the app in each host.
  const writer: RequestAsker = change ? "app" : asker;
  const decide = (decision: AppRequestDecision) => {
    if (armed && !busy) onDecide(decision);
  };
  return (
    <RollupCard id={`app-request:${request.request_id}`} title={REQUEST_TITLE} icon="ShieldCheck" header="own" pending={open}>
      <section
        aria-label={request.card.title || REQUEST_TITLE}
        data-app-request-card={request.request_id}
        className={`${CARD_FRAME_CLASS} glass:glass-card-tile glass:[--tile:var(--system-orange)] glass:rounded-[16px] glass:border-primary/35 glass:glass-raised glass:p-4`}
      >
        <RollupHeader />
        <RollupBody className="space-y-2 pt-1.5">
          <div className="min-w-0">
            <p className="break-words text-xs font-medium leading-relaxed text-foreground">
              {request.card.title || request.op}
            </p>
            <p className="mt-0.5 break-words text-[11px] text-muted-foreground">{askLine(request, asker)}</p>
            {request.card.class_line && !NO_EFFECT_STATES.has(request.state) && (
              <p
                className={`mt-0.5 flex items-start gap-1 break-words text-[11px] ${hard ? "text-warning" : "text-muted-foreground"}`}
                data-app-request-class={request.class ?? ""}
              >
                {hard && <Icon name="AlertTriangle" size={12} className="mt-px shrink-0" />}
                {request.card.class_line}
              </p>
            )}
          </div>

          <div data-app-request-payload="">
            <p className="mb-1 flex items-center gap-1 text-[11px] text-muted-foreground">
              <Icon name={ASKER_ICON[writer] ?? ASKER_ICON.agent} size={12} className="shrink-0" />
              {askerMark(writer)}
            </p>
            <dl className="space-y-1 rounded-md border border-border bg-background/60 px-2.5 py-2">
              {rows.length === 0 && <div className="text-xs text-muted-foreground">The change holds no values.</div>}
              {rows.map((row) => (
                <div key={row.key} className="flex gap-3 text-xs" data-app-request-field={row.key}>
                  <dt className="w-24 shrink-0 pt-px text-muted-foreground">{row.label}</dt>
                  <dd className="min-w-0 flex-1 whitespace-pre-wrap break-words text-foreground">
                    {row.items ? (
                      <ul className="space-y-0.5" data-app-request-files="">
                        {row.items.map((item, i) => (
                          <li key={i} className="flex min-w-0 gap-1.5">
                            <span aria-hidden="true" className="text-muted-foreground">•</span>
                            <span className="min-w-0 break-words">
                              {item.words ? <span className="text-muted-foreground" data-app-request-words="">{item.words}</span> : null}
                              {item.words && item.name ? " " : null}
                              {item.name ? <CardFieldValue value={item.name} fenced={false} /> : null}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : row.old !== undefined ? (
                      <ChangeValues row={{ ...row, old: row.old }} />
                    ) : (
                      <CardFieldValue value={row.value} fenced={false} />
                    )}
                    {row.hint ? <span className="mt-0.5 block text-[11px] text-muted-foreground">{row.hint}</span> : null}
                  </dd>
                </div>
              ))}
            </dl>
          </div>

          {open && change?.notes?.length ? (
            <ul className="space-y-0.5 text-[11px] text-muted-foreground" data-app-request-notes="">
              {change.notes.map((n) => <li key={n} className="break-words">{n}</li>)}
            </ul>
          ) : null}
          {open && change?.kind === "create" ? (
            <p className="break-words text-[11px] text-muted-foreground" data-app-request-readers="">{PROJECT_READERS_LINE}</p>
          ) : null}
          {open && refused ? (
            <p role="status" className="flex items-start gap-1 break-words text-[11px] text-warning" data-app-request-refused="">
              <Icon name="AlertTriangle" size={12} className="mt-px shrink-0" />
              {REFUSED_FILE_LINE}
            </p>
          ) : null}
          {open ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant={refused ? "secondary" : undefined}
                size="sm"
                icon="Check"
                loading={busy === "approve"}
                disabled={busy !== null}
                aria-disabled={!armed || undefined}
                onClick={() => decide("approve")}
                data-app-request-approve=""
              >
                {busy === "approve" ? "Approving…" : "Approve"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                loading={busy === "decline"}
                disabled={busy !== null}
                aria-disabled={!armed || undefined}
                onClick={() => decide("decline")}
                data-app-request-decline=""
              >
                {busy === "decline" ? "Declining…" : "Decline"}
              </Button>
              {error ? (
                <span role="alert" className="text-[10px] text-destructive" data-app-request-error="">
                  {error}
                </span>
              ) : (
                <span className="text-[10px] text-muted-foreground">
                  {REQUEST_HINT} {expiryText(request.expires_at, now)}.
                </span>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={Object.hasOwn(STATE_TONE, request.state) ? STATE_TONE[request.state] : "neutral"} size="xs">
                {request.state === "awaiting" ? stateWords("expired") : stateWords(request.state)}
              </Badge>
              {act && (
                <Button variant="secondary" size="sm" icon={act.icon} aria-disabled={!armed || undefined}
                  onClick={() => { if (armed) act.onClick(); }} data-app-request-act="">
                  {act.label}
                </Button>
              )}
              {note && (
                <span role="status" className="min-w-0 break-words text-[10px] text-muted-foreground" data-app-request-note="">
                  {note}
                </span>
              )}
            </div>
          )}
        </RollupBody>
      </section>
    </RollupCard>
  );
}

export default function AppRequestCard(props: AppRequestCardProps) {
  const [armed, setArmed] = useState(false);
  const saved = useMemberZone();
  useEffect(() => {
    const t = setTimeout(() => setArmed(true), ARM_MS);
    return () => clearTimeout(t);
  }, []);
  return <AppRequestCardView {...props} zone={props.zone ?? snoozeZone(saved)} armed={armed} />;
}
