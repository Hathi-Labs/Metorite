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
 *
 * CLD-3b: Start on a Claude cloud place starts NOTHING here. It copies the
 * prompt, opens claude.ai and shows the hand-off card (`lib/cloudHandoff.ts`).
 */

import Link from "next/link";
import { useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";

import {
  type PickPlace,
  askLineBody,
  chooseStart,
  instructionOf,
  isCloudPlace,
  pickKey,
  readLastPlace,
  startKey,
  writeLastPlace,
} from "../lib/agentBlock";
import { BLOCK_COPY, STARTERS } from "../lib/agentBlockCopy";
import { type AgentStartResult, newIdempotencyKey } from "../lib/agentRuns";
import { CONNECT_AGENT_HREF, MAX_INSTRUCTION, startFailure } from "../lib/askAgent";
import { ProjectsApiError, agentRunsApi } from "../lib/api";
import { type Handoff, cloudPrompt, handOff } from "../lib/cloudHandoff";
import { AgentBlockFrame } from "./AgentBlockFrame";
import { AgentBlockHead } from "./AgentBlockHead";
import { PlaceLine, PlaceList } from "./AgentPlacePick";
import { StartNote } from "./AgentWhere";
import { CloudHandoff } from "./CloudHandoff";

interface Props {
  taskId: string;
  projectId: string;
  /** The member, for the key of the last machine. */
  email: string;
  places: readonly PickPlace[];
  onStarted: (result: AgentStartResult) => void;
  /** CLD-3b: the number and the organization, for the prompt of a hand-off. */
  taskNumber?: number | null;
  org?: string | null;
  /** The list ends with "Add a place". */
  addPlace?: boolean;
  /** The hand-off card opened (true) or closed. The panel then looks for the new session. */
  onHandoff?: (waiting: boolean) => void;
  /** The first box text, for "Try again" after a start that did not go. */
  initialText?: string;
  /** Open the box at once, for "Ask for a change" and "Try again". */
  startOpen?: boolean;
  /** Open the list of machines at once, for "Change". */
  startPicking?: boolean;
}

export function AgentAskLine({
  taskId,
  projectId,
  email,
  places,
  onStarted,
  taskNumber,
  org,
  addPlace = false,
  onHandoff,
  initialText = "",
  startOpen = false,
  startPicking = false,
}: Props) {
  const [open, setOpen] = useState(startOpen);
  const [text, setText] = useState(initialText);
  const [picking, setPicking] = useState(startPicking);
  const [last] = useState<string | null>(() => readLastPlace(email, projectId));
  const [chosen, setChosen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [handoff, setHandoff] = useState<Handoff | null>(null);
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

  const place = chooseStart(places, last, chosen) as PickPlace;
  /** A press here starts nothing by itself: it leaves a request. */
  const waits = place.starts === "when_open" && !isCloudPlace(place);

  async function start() {
    if (busy) return;
    setBusy(true);
    setError(null);
    if (isCloudPlace(place)) {
      const task = { id: taskId, number: taskNumber, org };
      setHandoff(await handOff(cloudPrompt(task, text, window.location.origin)));
      setBusy(false);
      onHandoff?.(true);
      return;
    }
    try {
      const body = instructionOf(text).slice(0, MAX_INSTRUCTION);
      attempt.current = startKey(attempt.current, place.id, body, newIdempotencyKey);
      // FORGE-9d: a press starts a NEW run, so it never answers a run's open question.
      const result = await agentRunsApi.start(taskId, askLineBody(place.id, body, attempt.current.key));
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

  if (handoff) {
    return (
      <AgentBlockFrame state="handoff" label={BLOCK_COPY.askLabel}>
        <AgentBlockHead
          icon="Cloud"
          title={BLOCK_COPY.handoffTitle}
          end={
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setHandoff(null);
                onHandoff?.(false);
              }}
            >
              {BLOCK_COPY.goBack}
            </Button>
          }
        />
        <CloudHandoff handoff={handoff} />
      </AgentBlockFrame>
    );
  }

  return (
    <AgentBlockFrame
      state="ask"
      label={BLOCK_COPY.askLabel}
      foot={<PlaceLine place={place} places={places} picking={picking} onToggle={() => setPicking((v) => !v)} />}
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
              icon={waits ? "Send" : "Play"}
              data-agent-start=""
              loading={busy}
              onClick={() => void start()}
            >
              {waits ? BLOCK_COPY.sendRequest : BLOCK_COPY.startOn(place.name)}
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
          <Button size="sm" icon={waits ? "Send" : "Play"} data-agent-start="" loading={busy} onClick={() => void start()}>
            {waits ? BLOCK_COPY.sendRequest : BLOCK_COPY.start}
          </Button>
        </div>
      )}

      <StartNote place={place} places={places} />

      {picking ? (
        <PlaceList
          places={places}
          placeId={pickKey(place)}
          addPlace={addPlace}
          onPick={(key) => {
            setChosen(key);
            setPicking(false);
          }}
        />
      ) : null}

      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </AgentBlockFrame>
  );
}
