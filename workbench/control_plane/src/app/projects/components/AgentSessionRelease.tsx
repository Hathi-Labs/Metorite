"use client";

/**
 * "Release all runs" in the details of a session on the Agents map (WS-MCP
 * SW-62 item 4, task 4137).
 *
 * The member presses the button, and the shared `ConfirmDialog` says how many
 * runs it releases. On a yes, the route releases them. When some runs wait on
 * a person, the route answers 409 and the same dialog asks again with their
 * count. After a release, a success toast says what happened and the map reads
 * again. A released session leaves the map, so its details close, and the
 * toast keeps the result in view. A failure, and a release that ended no run,
 * stay as a line under the button, and the map reads again after them too.
 * The rules and the words are in `lib/sessionRelease.ts`.
 */
import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";

import { agentRunsApi } from "../lib/api";
import {
  type ReleaseCall,
  SESSION_RELEASE_COPY,
  openRuns,
  releaseAftermath,
  releaseAsk,
  releaseOffered,
  releaseWaitBody,
  runRelease,
} from "../lib/sessionRelease";
import type { SessionRead } from "../lib/agentSessionReads";

type Step = { kind: "idle" } | { kind: "ask" } | { kind: "wait"; waiting: number };

/** One toast for each release of a session: a second release replaces it. */
const RELEASE_TOAST_KEY = "projects:agents:release-session";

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
  /** Reads the map again after a release, and after a failure. */
  onReleased?: () => void;
  call?: ReleaseCall;
}) {
  const toast = useToast();
  const [step, setStep] = useState<Step>({ kind: "idle" });
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  if (!releaseOffered(read) && !failure) return null;
  const open = read?.kind === "ready" ? openRuns(read.runs).length : 0;
  const ask = releaseAsk(open, name);

  async function release(confirm: boolean) {
    if (busy) return;
    setBusy(true);
    const next = releaseAftermath(await runRelease(call, sessionId, { confirm, projectId }));
    setBusy(false);
    if (next.ask !== null) {
      setStep({ kind: "wait", waiting: next.ask });
      return;
    }
    setStep({ kind: "idle" });
    setFailure(next.failure);
    if (next.toast) toast.show({ key: RELEASE_TOAST_KEY, variant: "success", title: next.toast });
    if (next.reread) onReleased?.();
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
              setFailure(null);
              setStep({ kind: "ask" });
            }}
          >
            {SESSION_RELEASE_COPY.button}
          </Button>
        </div>
      ) : null}
      {failure ? (
        <p role="alert" className="text-xs text-destructive">
          {failure}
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
