"use client";

/**
 * "Release all runs" in the details of a session on the Agents map (WS-MCP
 * SW-62 item 4, task 4137).
 *
 * The member presses the button, and the shared `ConfirmDialog` says how many
 * runs it releases. On a yes, the route releases them. When some runs wait on
 * a person, the route answers 409 and the same dialog asks again with their
 * count. After a release, the line says what happened and the map reads again.
 * The rules and the words are in `lib/sessionRelease.ts`.
 */
import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";

import { agentRunsApi } from "../lib/api";
import {
  type ReleaseCall,
  SESSION_RELEASE_COPY,
  openRuns,
  releaseAsk,
  releaseDone,
  releaseOffered,
  releaseWaitBody,
  runRelease,
} from "../lib/sessionRelease";
import type { SessionRead } from "../lib/agentSessionReads";

type Step = { kind: "idle" } | { kind: "ask" } | { kind: "wait"; waiting: number };

export function AgentSessionRelease({
  sessionId,
  name,
  read,
  projectId,
  onReleased,
  call = agentRunsApi.releaseSession,
}: {
  sessionId: string;
  name: string;
  read: SessionRead | undefined;
  projectId?: string;
  /** Reads the map again after a release. */
  onReleased?: () => void;
  call?: ReleaseCall;
}) {
  const [step, setStep] = useState<Step>({ kind: "idle" });
  const [busy, setBusy] = useState(false);
  const [line, setLine] = useState<{ text: string; failed: boolean } | null>(null);
  if (!releaseOffered(read) && !line) return null;
  const open = read?.kind === "ready" ? openRuns(read.runs).length : 0;
  const ask = releaseAsk(open, name);

  async function release(confirm: boolean) {
    if (busy) return;
    setBusy(true);
    const outcome = await runRelease(call, sessionId, { confirm, projectId });
    setBusy(false);
    if (outcome.kind === "ask") {
      setStep({ kind: "wait", waiting: outcome.waiting });
      return;
    }
    setStep({ kind: "idle" });
    if (outcome.kind === "done") {
      setLine({ text: releaseDone(outcome.result), failed: false });
      onReleased?.();
    } else {
      setLine({ text: outcome.message, failed: true });
    }
  }

  return (
    <div className="flex flex-col gap-1.5" data-agent-session-release="">
      {releaseOffered(read) ? (
        <div>
          <Button
            variant="secondary"
            size="sm"
            icon={SESSION_RELEASE_COPY.icon}
            disabled={busy}
            onClick={() => {
              setLine(null);
              setStep({ kind: "ask" });
            }}
          >
            {SESSION_RELEASE_COPY.button}
          </Button>
        </div>
      ) : null}
      {line ? (
        <p role="status" className={`text-xs ${line.failed ? "text-destructive" : "text-muted-foreground"}`}>
          {line.text}
        </p>
      ) : null}
      <ConfirmDialog
        open={step.kind !== "idle"}
        title={step.kind === "wait" ? SESSION_RELEASE_COPY.waitTitle : SESSION_RELEASE_COPY.title}
        body={step.kind === "wait" ? releaseWaitBody(step.waiting) : ask.body}
        note={SESSION_RELEASE_COPY.note}
        confirmLabel={step.kind === "wait" ? SESSION_RELEASE_COPY.waitConfirm : ask.confirmLabel}
        icon={SESSION_RELEASE_COPY.icon}
        busy={busy}
        onConfirm={() => void release(step.kind === "wait")}
        onCancel={() => setStep({ kind: "idle" })}
      />
    </div>
  );
}

export default AgentSessionRelease;
