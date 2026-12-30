"use client";

/**
 * Which computer, and what happens there (task 7309).
 *
 * The owner pressed Start on an old sign-in and saw no session, no computer
 * and no way in. These three small parts say it in plain words, before the
 * start, while the request waits, and while the session runs.
 */

import Link from "next/link";
import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { type PickPlace, isCloudPlace, openNameOf } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { CONNECT_AGENT_HREF } from "../lib/askAgent";

function ConnectLink() {
  return (
    <Link href={CONNECT_AGENT_HREF} className="text-primary hover:underline" data-agent-connect="">
      {BLOCK_COPY.connectSoon}
    </Link>
  );
}

/**
 * Before a start: what a press does when nothing starts by itself. Nothing
 * draws for a machine that starts now, because "Starts right away" says it.
 */
export function StartNote({ place, places }: { place: PickPlace; places: readonly PickPlace[] }) {
  if (place.starts === "now" || isCloudPlace(place)) return null;
  return (
    <p className="break-words text-xs text-muted-foreground" data-agent-start-note={place.starts}>
      {place.starts === "offline"
        ? BLOCK_COPY.offlineNote(place.name)
        : BLOCK_COPY.whenOpenNote(openNameOf(place.name))}
      {places.some((p) => p.starts === "now") ? null : (
        <>
          {" "}
          <ConnectLink />
        </>
      )}
    </p>
  );
}

/**
 * While a request waits for the member: the prompt that starts it, to copy.
 * The press makes the prompt, because the address of this app is in it.
 */
export function WaitsHelp({ name, promptFor }: { name: string; promptFor: (origin: string) => string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const [prompt, setPrompt] = useState("");

  async function copy() {
    const text = promptFor(window.location.origin);
    setPrompt(text);
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="space-y-2 text-xs text-muted-foreground" data-agent-waits-help="">
      <p>{BLOCK_COPY.waitsHow(openNameOf(name))}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="secondary"
          icon={state === "copied" ? "Check" : "Copy"}
          data-agent-copy-prompt=""
          onClick={() => void copy()}
        >
          {state === "copied" ? BLOCK_COPY.copied : BLOCK_COPY.copyPrompt}
        </Button>
        <ConnectLink />
      </div>
      {state === "failed" ? (
        <code className="block whitespace-pre-wrap break-words rounded border border-border bg-muted px-2 py-1 text-foreground">
          {prompt}
        </code>
      ) : null}
    </div>
  );
}

/** While a session runs: its computer, always, also when nobody named one. */
export function WhereLine({ machine }: { machine: string | null }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1" data-agent-where="">
      <Icon name="Monitor" size={12} className="shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{machine ? BLOCK_COPY.onMachine(machine) : BLOCK_COPY.noMachine}</span>
    </span>
  );
}
