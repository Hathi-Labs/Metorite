"use client";

/**
 * The Ask state of the agent block (FORGE-W5, `metorite_forge.md` §11.6).
 *
 * Who does what, and what they see next: a member presses Start, and an agent
 * starts on the machine in the foot. Or the member presses the line, writes
 * what to do (a chip fills the words), and presses Start. The block then
 * reads "Starting on <machine>". No text means "Work on this task".
 *
 * The start is the one route of EA-12d (`agentRunsApi.start`). The machine
 * comes from the places of §11.4. `Change` is absent with one place, and
 * with none the line says "Connect a machine".
 */

import Link from "next/link";
import { useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";

import { type BlockPlace, chooseStart, instructionOf, readLastPlace, startKey, writeLastPlace } from "../lib/agentBlock";
import { BLOCK_COPY, STARTERS } from "../lib/agentBlockCopy";
import { type AgentStartResult, newIdempotencyKey } from "../lib/agentRuns";
import { CONNECT_AGENT_HREF, MAX_INSTRUCTION, startFailure } from "../lib/askAgent";
import { ProjectsApiError, agentRunsApi } from "../lib/api";
import { AgentBlockFrame } from "./AgentBlockFrame";
import { PlaceMark } from "./AgentPlaceMark";

interface Props {
  taskId: string;
  projectId: string;
  /** The member, for the key of the last machine. */
  email: string;
  places: readonly BlockPlace[];
  onStarted: (result: AgentStartResult) => void;
  /** The first box text, for "Try again" after a start that did not go. */
  initialText?: string;
  /** Open the box at once, for "Ask for a change" and "Try again". */
  startOpen?: boolean;
  /** Open the list of machines at once, for "Change". */
  startPicking?: boolean;
}

export function AgentAskLine({ taskId, projectId, email, places, onStarted, initialText = "", startOpen = false, startPicking = false }: Props) {
  const [open, setOpen] = useState(startOpen);
  const [text, setText] = useState(initialText);
  const [picking, setPicking] = useState(startPicking);
  const [chosen, setChosen] = useState<string | null>(() => readLastPlace(email, projectId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const line = useRef<HTMLDivElement | null>(null);
  /** The key of the last start that did not finish, for a retry of the same words. */
  const attempt = useRef<{ sig: string; key: string } | null>(null);

  // No place at all: one line, with the link to connect one.
  if (places.length === 0) {
    return (
      <AgentBlockFrame state="connect" label={BLOCK_COPY.askLabel}>
        <div className="flex min-w-0 items-center gap-2 text-sm">
          <Icon name="Bot" size={14} className="shrink-0 text-muted-foreground" aria-hidden />
          <Link href={CONNECT_AGENT_HREF} className="min-w-0 truncate text-primary hover:underline" data-agent-connect="">
            {BLOCK_COPY.connect}
          </Link>
        </div>
      </AgentBlockFrame>
    );
  }

  const place = chooseStart(places, chosen) as BlockPlace;

  async function start() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const body = instructionOf(text).slice(0, MAX_INSTRUCTION);
      attempt.current = startKey(attempt.current, place.id, body, newIdempotencyKey);
      const result = await agentRunsApi.start(taskId, {
        connection_id: place.id,
        body,
        idempotency_key: attempt.current.key,
      });
      attempt.current = null;
      writeLastPlace(email, projectId, place.id);
      setText("");
      onStarted(result);
    } catch (err) {
      const status = err instanceof ProjectsApiError ? err.status : undefined;
      setError(startFailure(status, err instanceof Error ? err.message : undefined));
    } finally {
      setBusy(false);
    }
  }

  function openBox() {
    setOpen(true);
    requestAnimationFrame(() => box.current?.focus());
  }

  return (
    <AgentBlockFrame
      state="ask"
      label={BLOCK_COPY.askLabel}
      foot={
        <>
          <PlaceMark place={place} />
          {place.startsText ? <span className="min-w-0">{place.startsText}</span> : null}
          {places.length > 1 ? (
            <Button
              className="ml-auto"
              variant="ghost"
              size="sm"
              data-agent-change-place=""
              aria-expanded={picking}
              onClick={() => setPicking((v) => !v)}
            >
              {BLOCK_COPY.change}
            </Button>
          ) : null}
        </>
      }
    >
      {open ? (
        <div className="space-y-2" data-agent-ask-box="">
          <Textarea
            ref={box}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              // Enter starts the agent, Shift+Enter makes a new line.
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void start();
              }
              // Escape closes the box, keeps the words, and gives the focus back.
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setOpen(false);
                requestAnimationFrame(() => line.current?.querySelector("button")?.focus());
              }
            }}
            aria-label={BLOCK_COPY.boxLabel}
            aria-keyshortcuts="Enter Escape"
            placeholder={BLOCK_COPY.boxPlaceholder}
            rows={3}
            inputSize="sm"
            maxLength={MAX_INSTRUCTION}
            disabled={busy}
          />
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Starters">
            {STARTERS.map((chip) => (
              <Button
                key={chip.id}
                variant="secondary"
                size="sm"
                data-agent-starter={chip.id}
                disabled={busy}
                onClick={() => {
                  setText(chip.text);
                  box.current?.focus();
                }}
              >
                {chip.label}
              </Button>
            ))}
            <Button
              className="ml-auto"
              size="sm"
              icon="Play"
              data-agent-start=""
              loading={busy}
              onClick={() => void start()}
            >
              {BLOCK_COPY.startOn(place.name)}
            </Button>
          </div>
        </div>
      ) : (
        <div ref={line} className="flex min-w-0 items-center gap-2" data-agent-ask-line="">
          <Button
            className="min-w-0 flex-1 gap-2 text-sm font-normal text-muted-foreground"
            variant="text"
            size="none"
            layout="flex items-center justify-start"
            data-ask-agent=""
            onClick={openBox}
          >
            <Icon name="Bot" size={14} className="shrink-0" aria-hidden />
            <span className="truncate">{BLOCK_COPY.askLine}</span>
          </Button>
          <Button size="sm" icon="Play" data-agent-start="" loading={busy} onClick={() => void start()}>
            {BLOCK_COPY.start}
          </Button>
        </div>
      )}

      {picking ? (
        <div role="group" aria-label={BLOCK_COPY.pickLabel} className="space-y-0.5 border-t border-border pt-2" data-agent-places="">
          {places.map((p) => (
            <Button
              key={p.id}
              variant="ghost"
              size="none"
              layout="flex items-center"
              selected={p.id === place.id}
              className="w-full gap-2 px-2 py-2 text-left"
              onClick={() => {
                setChosen(p.id);
                setPicking(false);
              }}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-foreground">{p.name}</span>
                {p.detail ? <span className="block truncate text-xs text-muted-foreground">{p.detail}</span> : null}
              </span>
              <span className={`shrink-0 text-xs ${p.starts === "now" ? "text-success" : "text-muted-foreground"}`}>
                {p.startsText}
              </span>
            </Button>
          ))}
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </AgentBlockFrame>
  );
}
