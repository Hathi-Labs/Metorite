"use client";

/**
 * The two tokens of one machine, drawn (FORGE-8d-3, task 6932). Spec:
 * `project-docs/specs/metorite_forge.md` §14.2, P1 to P14.
 *
 * - `PairTokens`: "Show the two tokens" on the one row of a machine.
 * - `NewTokensDialog`: the new tokens of a rotation, each with its command. A
 *   runner token alone uses it too (P13).
 *
 * ⚠️ The raw tokens live in the state of the open dialog only. They are in no
 * URL, no storage, no log, no toast and no cached list. `BoxConnect.test.tsx`
 * scans this file. The requests and the rules are in `../lib/machinePair.ts`.
 * This file holds no timer: the poll is in `../lib/boxSeen.ts`, and it gets the
 * id of the runner connection and never a token.
 */

import { useEffect, useRef, useState, type MutableRefObject } from "react";

import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import Modal from "@/components/ui/Modal";

import { dayText, type AgentConnection } from "../lib/agents";
import {
  CONNECT_COMMAND,
  TOKEN_LABEL,
  TOKEN_USE,
  machineName,
  oldTokenWords,
  rotatedSeenWords,
  type MachineRows,
  type NewTokens,
  type TokenKind,
} from "../lib/machinePair";
import { CLOSE_ASK_BODY, NewAddressMark, TokenField, useTokenCloseGuard } from "./BoxConnect";
import { BoxSeenStatus, useBoxSeen } from "./BoxSeen";
import { Command, Note, Step } from "./RunAgentsHere";

/** The question of the close, while two tokens show. */
export const CLOSE_ASK_BOTH = "You will not see these tokens again. Close anyway?";

const KINDS: readonly TokenKind[] = ["agent", "runner"];

// ── The two rows below the one row (P4) ────────────────────────────────────

/** "Show the two tokens", closed at first. Each token has its own Revoke. */
export function PairTokens({
  pair,
  onRevoke,
  initialOpen = false,
}: {
  pair: MachineRows;
  onRevoke: (row: AgentConnection, kind: TokenKind) => void;
  /** Starts open, for a render without a press. */
  initialOpen?: boolean;
}) {
  const name = machineName(pair);
  return (
    <CollapsibleSection
      label="Show the two tokens"
      ariaLabel={`Show the two tokens of ${name}`}
      defaultOpen={initialOpen}
      className="border-t border-border pt-2"
    >
      <ul data-testid="pair-tokens" className="flex flex-col gap-2 pt-1">
        {KINDS.map((kind) => (
          <li
            key={kind}
            data-testid={`pair-token-${kind}`}
            data-agent-id={pair[kind].id}
            className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2"
          >
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <span className="text-xs font-medium text-foreground">{TOKEN_LABEL[kind]}</span>
              <span className="text-xs text-muted-foreground">{TOKEN_USE[kind]}</span>
              <span className="text-xs text-muted-foreground">
                Last used: {dayText(pair[kind].last_used_at)}. Expires: {dayText(pair[kind].expires_at)}.
              </span>
              <NewAddressMark row={pair[kind]} />
            </div>
            <Button
              variant="secondary"
              size="sm"
              icon="Unplug"
              onClick={() => onRevoke(pair[kind], kind)}
              aria-label={`Revoke the ${TOKEN_LABEL[kind].toLowerCase()} of ${name}`}
            >
              Revoke
            </Button>
          </li>
        ))}
      </ul>
    </CollapsibleSection>
  );
}

// ── The new tokens (P11, P12, P14) ─────────────────────────────────────────

/** The poll of the runner token. It mounts only with a new runner token, so it starts after the rotation. */
function RunnerSeen({ id, now }: { id: string; now: boolean }) {
  const seen = useBoxSeen(id, true);
  return <BoxSeenStatus state={seen} rotate now={now} words={rotatedSeenWords(now)} />;
}

/** The new tokens, each with the command that takes it. */
export function NewTokensPanel({
  tokens,
  onDone,
  onRetry,
  holdRef,
  busyRef,
}: {
  tokens: NewTokens;
  onDone: () => void;
  /** "Try again" for the runner token only. It gives the tokens back, with the new one when it came. */
  onRetry: (held: NewTokens) => Promise<NewTokens>;
  /** True until each token that shows is copied, so a close asks first. */
  holdRef?: MutableRefObject<boolean>;
  /** True while a new token is on its way. A close then would lose it. */
  busyRef?: MutableRefObject<boolean>;
}) {
  // The raw tokens. They live here only, and they go when this component unmounts.
  const [held, setHeld] = useState(tokens);
  const [busy, setBusy] = useState(false);
  const copied = useRef(new Set<TokenKind>());
  const shown = KINDS.filter((kind) => held[kind] !== null);
  const count = shown.length;
  useEffect(() => {
    if (holdRef) holdRef.current = copied.current.size < count;
    return () => {
      if (holdRef) holdRef.current = false;
    };
  }, [holdRef, count]);
  const took = (kind: TokenKind) => {
    copied.current.add(kind);
    if (holdRef && copied.current.size === count) holdRef.current = false;
  };

  async function retry(): Promise<void> {
    if (busyRef) busyRef.current = true;
    setBusy(true);
    try {
      setHeld(await onRetry(held));
    } finally {
      if (busyRef) busyRef.current = false;
      setBusy(false);
    }
  }

  return (
    <div data-testid="new-tokens-panel" className="flex flex-col gap-4">
      <p data-testid="new-tokens-old" className="text-sm text-foreground">
        {oldTokenWords(held)}
      </p>
      <ol className="flex list-decimal flex-col gap-4 pl-5 text-sm text-foreground">
        {shown.map((kind) => (
          <Step
            key={kind}
            id={`rotate-${kind}`}
            title={`On ${held.name}, run this command. Then paste the ${TOKEN_LABEL[kind].toLowerCase()}.`}
          >
            <Command text={CONNECT_COMMAND[kind]} label={`Copy the command for the ${TOKEN_LABEL[kind].toLowerCase()}`} />
            <TokenField issued={held[kind]!} label={TOKEN_LABEL[kind]} onCopied={() => took(kind)} />
            <Note>Nothing shows while you paste. This token stops on {dayText(held[kind]!.expires_at)}.</Note>
          </Step>
        ))}
      </ol>
      {held.trouble ? (
        <div className="flex flex-col items-start gap-2 rounded-md border border-border bg-muted px-3 py-2">
          <p data-testid="new-tokens-trouble" role="alert" className="text-xs text-destructive">
            {held.trouble.message}
          </p>
          <Button variant="secondary" size="sm" icon="RefreshCw" loading={busy} onClick={() => void retry()}>
            Try again
          </Button>
        </div>
      ) : null}
      {held.runner ? <RunnerSeen id={held.runner.connection_id} now={held.now} /> : null}
      <div className="flex justify-end">
        <Button variant="primary" size="sm" disabled={busy} onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

/** The panel in a dialog. `tokens` null means closed. */
export function NewTokensDialog({
  tokens,
  onClose,
  onRetry,
}: {
  tokens: NewTokens | null;
  onClose: () => void;
  onRetry: (held: NewTokens) => Promise<NewTokens>;
}) {
  const both = tokens?.ids != null;
  const guard = useTokenCloseGuard(onClose, both ? CLOSE_ASK_BOTH : CLOSE_ASK_BODY);
  const busyRef = useRef(false);
  // The dialog keeps its last title while it closes, as `ConfirmDialog` does.
  const live = both ? "New tokens for this machine" : "New runner token";
  const [title, setTitle] = useState(live);
  if (tokens && title !== live) setTitle(live);
  const request = () => (busyRef.current ? undefined : guard.request());
  return (
    <>
      <Modal
        open={tokens !== null}
        onClose={request}
        title={title}
        icon="KeyRound"
        size="lg"
      >
        {/* Mounted only while open, so the tokens leave state on close. */}
        {tokens ? (
          <div className="p-4">
            <NewTokensPanel tokens={tokens} onDone={request} onRetry={onRetry} holdRef={guard.holdRef} busyRef={busyRef} />
          </div>
        ) : null}
      </Modal>
      {guard.dialog}
    </>
  );
}
