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
 *
 * FORGE-READY (§21.6): with `ready`, `places` holds only places that take a
 * start now. The computers that are not ready are in one folded line. With no
 * place at all, the line says why, and it has no Start button.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";

import {
  type PickPlace,
  type ReadyPlaces,
  askLineBody,
  chooseStart,
  instructionOf,
  isCloudPlace,
  pickKey,
  readLastPlace,
  startKey,
  waitsForMember,
  writeLastPlace,
} from "../lib/agentBlock";
import { BLOCK_COPY, STARTERS } from "../lib/agentBlockCopy";
import { type AgentStartResult, newIdempotencyKey } from "../lib/agentRuns";
import { CONNECT_AGENT_HREF, MAX_INSTRUCTION, failureOf, notReadyOf, startFailure } from "../lib/askAgent";
import { leftText } from "../lib/agentPlaces";
import { agentRunsApi } from "../lib/api";
import { type Handoff, cloudPrompt, handOff } from "../lib/cloudHandoff";
import { AgentBlockFrame } from "./AgentBlockFrame";
import { AgentBlockHead } from "./AgentBlockHead";
import { PlaceLine, PlaceList } from "./AgentPlacePick";
import { StartNote } from "./AgentWhere";
import { CloudHandoff } from "./CloudHandoff";
import { NoneReady, NotReadyFold } from "./NotReadyPlaces";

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
  /** READY-4: the line is the box of "Ask for a change". It needs words, and the host closes it. */
  change?: { onText: (text: string) => void; onClose: () => void } | null;
  /** Open the list of machines at once, for "Change". */
  startPicking?: boolean;
  /** FORGE-READY: the computers of the ready mode. Null or absent: the mode is off. */
  ready?: ReadyPlaces | null;
  /** FORGE-READY: a start was refused, so the list is old. The host reads it again. */
  onRefused?: () => void;
  /** FORGE-READY (§21.7): the start of the card before this line, which the server refused. */
  refused?: RefusedStart | null;
}

/** A refused start: its place, and its key, so a retry of the same words is the same start. */
export interface RefusedStart {
  placeId: string;
  attempt: { sig: string; key: string };
  error: string;
}

/**
 * "Start on <machine>" of the card (FORGE-READY, §21.7): the same request as a
 * press of the line. It is outside the line, because it must finish for the task
 * of the press also when the card is closed. It throws on a refusal.
 */
export function startOnPlace(taskId: string, placeId: string, body: string, key: string): Promise<AgentStartResult> {
  return agentRunsApi.start(taskId, askLineBody(placeId, body, key));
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
  change = null,
  startPicking = false,
  ready = null,
  onRefused,
  refused = null,
}: Props) {
  const [open, setOpen] = useState(startOpen);
  const [text, setText] = useState(initialText);
  const [picking, setPicking] = useState(startPicking);
  const [last] = useState<string | null>(() => readLastPlace(email, projectId));
  const [chosen, setChosen] = useState<string | null>(refused?.placeId ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(refused?.error ?? null);
  const [handoff, setHandoff] = useState<Handoff | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const line = useRef<HTMLDivElement | null>(null);
  /** The key of the last start that did not finish, for a retry of the same words. */
  const attempt = useRef<{ sig: string; key: string } | null>(refused?.attempt ?? null);

  // The button of the finished card is gone now, so the cursor goes to the box.
  const forChange = change !== null;
  useEffect(() => {
    if (forChange) box.current?.focus();
  }, [forChange]);

  function write(words: string) {
    setText(words);
    change?.onText(words);
  }

  const notReady = ready?.notReady ?? [];
  /** FORGE-READY: no place takes a start now, and the block says why. */
  const stuck = places.length === 0 && notReady.length > 0;

  // No place at all: one line, with the link to connect one.
  if (places.length === 0 && !stuck) {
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

  const place = chooseStart(places, last, chosen);
  /** A press here starts nothing by itself: it leaves a request. */
  const waits = waitsForMember(place);

  async function start(place: PickPlace) {
    if (busy || (change && !text.trim())) return;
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
      write("");
      onStarted(result);
    } catch (err) {
      setError(startFailure(...failureOf(err)));
      if (ready || notReadyOf(err)) onRefused?.();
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
      state={stuck ? "none-ready" : "ask"}
      label={BLOCK_COPY.askLabel}
      foot={place ? <PlaceLine place={place} places={places} picking={picking} onToggle={() => setPicking((v) => !v)} /> : null}
    >
      {place ? null : <NoneReady places={notReady} />}
      {/* ONE box in both states, so a person who types keeps the words, the focus and the caret. */}
      {open ? (
        <div className="space-y-2" data-agent-ask-box="">
          <Textarea
            ref={box}
            value={text}
            onChange={(e) => write(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "Escape" && change) {
                e.preventDefault();
                e.stopPropagation();
                change.onClose();
                return;
              }
              if (!place) return;
              // Enter starts the agent, Shift+Enter makes a new line.
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void start(place);
              }
              // Escape closes the box, keeps the words, and gives the focus back.
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setOpen(false);
                requestAnimationFrame(() => line.current?.querySelector("button")?.focus());
              }
            }}
            aria-label={change ? BLOCK_COPY.changeBoxLabel : BLOCK_COPY.boxLabel}
            aria-keyshortcuts="Enter Escape"
            placeholder={change ? BLOCK_COPY.changePlaceholder : BLOCK_COPY.boxPlaceholder}
            rows={3}
            inputSize="sm"
            maxLength={MAX_INSTRUCTION}
            disabled={busy}
          />
          {place ? (
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={change ? "Start" : "Starters"}>
              {(change ? [] : STARTERS).map((chip) => (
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
                disabled={change !== null && !text.trim()}
                onClick={() => void start(place)}
              >
                {waits ? BLOCK_COPY.sendRequest : BLOCK_COPY.startOn(place.name)}
              </Button>
            </div>
          ) : null}
        </div>
      ) : place ? (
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
          <Button size="sm" icon={waits ? "Send" : "Play"} data-agent-start="" loading={busy} onClick={() => void start(place)}>
            {waits ? BLOCK_COPY.sendRequest : BLOCK_COPY.start}
          </Button>
        </div>
      ) : null}

      {place ? <StartNote place={place} places={places} /> : null}

      {place && picking ? (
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

      {/* With no place, the list above can hold the sentence of the refusal already. */}
      {error && !(stuck && notReady.some((p) => leftText(p) === error)) ? (
        <p role="alert" className="break-words text-xs text-destructive">
          {error}
        </p>
      ) : null}

      {/* With one ready place there is no list, so the line is under the place. */}
      {place && (picking || places.length === 1) ? <NotReadyFold places={notReady} /> : null}
    </AgentBlockFrame>
  );
}
