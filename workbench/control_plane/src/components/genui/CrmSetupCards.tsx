"use client";

/**
 * The two cards of the CRM setup chat (CRM-SET SET-1b, task 6264):
 * `crmSetupUnderstood` ("What I understood") and `crmSetupPath` ("Your sales
 * path"). Spec `crm_conversational.md` §15.2.
 *
 * Both WAIT on the member (family `waits`, paired with `"hitl": true`). They
 * edit in place, send one answer, and write nothing. The write is
 * `crm_apply_setup`, which shows its own confirmation card first.
 * Nothing is red and no score shows (§15.2, "Words").
 *
 * The pure side is `lib/crmSetupCards.ts`. Fence: `crmSetupCards.test.ts`.
 */

import { useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import GenUiText from "@/components/GenUiText";
import { DeclinedNote, NotNowButton, NotNowClose } from "@/components/NotNow";
import {
  CARD_BOX, G_BLOCK, G_FRAME, G_FRAME_ASK, MUTED, T_TEAL, TemplateBody, TemplateHead, str,
} from "@/components/genui/templateFrame";
import {
  PATH_LABEL, UNDERSTOOD_LABEL, factsFrom, pathAnswer, pathCount, pipelinesFrom, stageWin,
  understoodAnswer, winOf,
  type SetupFact, type SetupPipeline, type SetupStage,
} from "@/lib/crmSetupCards";
import { sentFormValues } from "@/lib/askOutcome";
import { cardExit, isDeclinedAnswer } from "@/lib/declineAnswer";
import { ANSWERED_IN_CHAT } from "@/lib/typedAnswer";
import { TYPE } from "@/lib/typeScale";

type Data = Record<string, unknown>;
interface Ctx { onAction?: (message: string) => void; answered?: string; onDecline?: () => void }

/** The lock, the decline and the one-shot exit that both cards share. */
function useAsk(ctx?: Ctx) {
  const declined = isDeclinedAnswer(ctx?.answered);
  const [sentHere, setSent] = useState(false);
  // An answer typed in the chat closes the card with no press. It is no "sent".
  const inChat = ctx?.answered === ANSWERED_IN_CHAT;
  const sent = sentHere || (!!ctx?.answered && !declined && !inChat);
  const inert = !ctx?.onAction && !sent && !declined;
  const locked = sent || inert || declined || inChat;
  const exit = useRef(cardExit());
  useEffect(() => {
    if (!locked) exit.current = cardExit();
  }, [locked]);
  const submit = (answer: string) => {
    const act = ctx?.onAction;
    if (!act || locked) return;
    exit.current.submit(() => {
      setSent(true);
      act(answer);
    });
  };
  const decline = () => {
    const off = ctx?.onDecline;
    if (!off || locked) return;
    exit.current.decline(off);
  };
  return { declined, sent, inChat, inert, locked, submit, decline, canDecline: !!ctx?.onDecline && !locked };
}

const PENCIL = "Pencil";

// ── What I understood ───────────────────────────────────────────────────────

export function CrmSetupUnderstood({ data, ctx }: { data: Data; ctx?: Ctx }) {
  const given = factsFrom(data.facts);
  const sentFacts = sentFormValues(ctx?.answered)?.facts;
  const [facts, setFacts] = useState<SetupFact[]>(() =>
    Array.isArray(sentFacts)
      ? sentFacts.map((t, i) => ({ text: str(t), source: given[i]?.source ?? "" }))
      : given);
  const [editing, setEditing] = useState<number | null>(null);
  const ask = useAsk(ctx);
  const title = data.title != null ? str(data.title) : "What I understood";
  const edit = (i: number, text: string) =>
    setFacts((p) => p.map((f, j) => (j === i ? { ...f, text } : f)));
  return (
    <div className={`${ask.locked ? G_FRAME : G_FRAME_ASK} ${T_TEAL}`} style={CARD_BOX}
      data-setup-card="understood">
      <TemplateHead icon="list-checks" gap={4} title={title}
        words={<GenUiText text={title} />}
        actions={ask.canDecline ? <NotNowClose onClick={ask.decline} /> : undefined} />
      <TemplateBody>
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {facts.map((f, i) => (
            <li key={i} className={`${G_BLOCK} flex min-w-0 items-start gap-2 px-2.5 py-2`}
              data-setup-fact="">
              <div className="min-w-0 flex-1">
                {editing === i && !ask.locked ? (
                  <Input inputSize="sm" autoFocus value={f.text} aria-label={`Edit line ${i + 1}`}
                    onChange={(e) => edit(i, e.target.value)}
                    onBlur={() => setEditing(null)}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === "Escape") setEditing(null); }} />
                ) : (
                  <div style={{ fontSize: TYPE.xs, color: "var(--foreground)", overflowWrap: "anywhere" }}>
                    {f.text}
                  </div>
                )}
                {f.source && (
                  <div style={{ ...MUTED, marginTop: 2 }} data-setup-source="">{f.source}</div>
                )}
              </div>
              {!ask.locked && (
                <Button variant="ghost" size="icon-xs" icon={PENCIL} aria-label={`Edit line ${i + 1}`}
                  title="Edit this line" onClick={() => setEditing(editing === i ? null : i)} />
              )}
            </li>
          ))}
        </ul>
        {!ask.locked && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button size="sm" disabled={!facts.some((f) => f.text.trim())}
              onClick={() => ask.submit(understoodAnswer(facts))}>
              {UNDERSTOOD_LABEL}
            </Button>
            {ask.canDecline && <NotNowButton onClick={ask.decline} />}
            <span style={MUTED}>Tap the pencil to fix a line first.</span>
          </div>
        )}
        {ask.declined && <DeclinedNote className="mt-3" />}
        {ask.inChat && (
          <div role="status" className="mt-3" style={MUTED}>Answered in the chat. Nothing was made.</div>
        )}
        {ask.sent && (
          <div role="status" className="mt-3 flex items-center gap-2">
            <Badge tone="success" icon="Check">Confirmed</Badge>
          </div>
        )}
        {ask.inert && <div className="mt-3" style={MUTED}>This card needs the live chat to answer.</div>}
      </TemplateBody>
    </div>
  );
}

// ── Your sales path ─────────────────────────────────────────────────────────

function StageChip({ stage, editing, locked, onEdit, onChange, onRemove }: {
  stage: SetupStage; editing: boolean; locked: boolean;
  onEdit: () => void; onChange: (s: SetupStage) => void; onRemove: () => void;
}) {
  const fixed = stage.type === "won" || stage.type === "lost";
  const win = stageWin(stage);
  if (editing && !locked) {
    return (
      <span className="inline-flex items-center gap-1" data-setup-chip="editing">
        <Input inputSize="sm" autoFocus value={stage.name} aria-label="Stage name" className="w-32"
          onChange={(e) => onChange({ ...stage, name: e.target.value })}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === "Escape") onEdit(); }} />
        {!fixed && (
          <Input inputSize="sm" type="number" min={0} max={100} aria-label="Win chance, percent" className="w-16"
            value={stage.win ?? ""}
            onChange={(e) => onChange({ ...stage, win: winOf(e.target.value) })}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === "Escape") onEdit(); }} />
        )}
        <Button variant="ghost" size="icon-xs" icon="Check" aria-label="Done" onClick={onEdit} />
        <Button variant="ghost" size="icon-xs" icon="X" aria-label={`Remove ${stage.name || "stage"}`}
          onClick={onRemove} />
      </span>
    );
  }
  return (
    <button type="button" disabled={locked} onClick={onEdit} data-setup-chip=""
      aria-label={locked ? undefined : `Edit ${stage.name}`}
      className={`${G_BLOCK} inline-flex max-w-full items-center gap-1.5 rounded-full border border-border px-2.5 py-1`}
      style={{ fontSize: TYPE.xs, color: "var(--foreground)", cursor: locked ? "default" : "pointer" }}>
      <span style={{ overflowWrap: "anywhere" }}>{stage.name}</span>
      {win != null && <span style={MUTED} data-setup-win="">{win}%</span>}
    </button>
  );
}

export function CrmSetupPath({ data, ctx }: { data: Data; ctx?: Ctx }) {
  const sentPlan = sentFormValues(ctx?.answered)?.pipelines;
  const [pipes, setPipes] = useState<SetupPipeline[]>(() =>
    pipelinesFrom(Array.isArray(sentPlan) ? sentPlan : data.pipelines));
  const [editing, setEditing] = useState<string | null>(null);
  const ask = useAsk(ctx);
  const title = data.title != null ? str(data.title) : "Your sales path";
  const setStage = (pi: number, si: number, next: SetupStage | null) =>
    setPipes((p) => p.map((pipe, i) => (i !== pi ? pipe : {
      ...pipe,
      stages: next ? pipe.stages.map((s, j) => (j === si ? next : s)) : pipe.stages.filter((_, j) => j !== si),
    })));
  const addStage = (pi: number) => {
    // A new stage goes before a closing (won or lost) stage, or at the end.
    const stages = pipes[pi]?.stages ?? [];
    const closing = stages.findIndex((s) => s.type === "won" || s.type === "lost");
    const at = closing < 0 ? stages.length : closing;
    setPipes((p) => p.map((pipe, i) => {
      if (i !== pi) return pipe;
      const list = [...pipe.stages];
      list.splice(at, 0, { name: "", type: "open", win: null });
      return { ...pipe, stages: list };
    }));
    setEditing(`${pi}:${at}`);
  };
  const rename = (pi: number, name: string) =>
    setPipes((p) => p.map((pipe, i) => (i === pi ? { ...pipe, name } : pipe)));
  const drop = (pi: number) => setPipes((p) => p.filter((_, i) => i !== pi));
  const ready = pipes.some((p) => p.name.trim() && p.stages.some((s) => s.name.trim()));
  return (
    <div className={`${ask.locked ? G_FRAME : G_FRAME_ASK} ${T_TEAL}`} style={CARD_BOX}
      data-setup-card="path">
      <TemplateHead icon="workflow" gap={4} title={title} words={<GenUiText text={title} />}
        aside={pipes.length ? pathCount(pipes) : undefined}
        actions={ask.canDecline ? <NotNowClose onClick={ask.decline} /> : undefined} />
      <TemplateBody>
        {data.question != null && (
          <div className="mb-2" style={MUTED}><GenUiText text={str(data.question)} /></div>
        )}
        <div className="mb-2" style={MUTED}>The % on a stage is the chance to win from there. Tap a stage to change it.</div>
        <div className="flex flex-col gap-2.5">
          {pipes.map((pipe, pi) => (
            <section key={pi} className={`${G_BLOCK} px-2.5 py-2`} data-setup-pipeline="">
              <div className="mb-1.5 flex items-center gap-2">
                {ask.locked ? (
                  <span style={{ fontSize: TYPE.xs, fontWeight: 600, color: "var(--foreground)" }}>{pipe.name}</span>
                ) : (
                  <Input inputSize="sm" value={pipe.name} aria-label="Pipeline name" className="min-w-0 flex-1"
                    onChange={(e) => rename(pi, e.target.value)} />
                )}
                {pipe.kind === "lead" && <Badge tone="neutral" size="xs">Leads</Badge>}
                {!ask.locked && pipes.length > 1 && (
                  <Button variant="ghost" size="icon-xs" icon="X" aria-label={`Remove ${pipe.name || "pipeline"}`}
                    onClick={() => drop(pi)} />
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {pipe.stages.map((s, si) => (
                  <StageChip key={si} stage={s} locked={ask.locked}
                    editing={editing === `${pi}:${si}`}
                    onEdit={() => setEditing(editing === `${pi}:${si}` ? null : `${pi}:${si}`)}
                    onChange={(n) => setStage(pi, si, n)}
                    onRemove={() => { setEditing(null); setStage(pi, si, null); }} />
                ))}
                {!ask.locked && (
                  <Button variant="ghost" size="sm" icon="Plus" onClick={() => addStage(pi)}>Add stage</Button>
                )}
              </div>
            </section>
          ))}
        </div>
        {!ask.locked && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button size="sm" disabled={!ready} onClick={() => ask.submit(pathAnswer(pipes))}>{PATH_LABEL}</Button>
            {ask.canDecline && <NotNowButton onClick={ask.decline} />}
            <span style={MUTED}>You see the whole list once more before anything is made.</span>
          </div>
        )}
        {ask.declined && <DeclinedNote className="mt-3" />}
        {ask.inChat && (
          <div role="status" className="mt-3" style={MUTED}>Answered in the chat. Nothing was made.</div>
        )}
        {ask.sent && (
          <div role="status" className="mt-3 flex items-center gap-2">
            <Badge tone="success" icon="Check">Plan sent</Badge>
          </div>
        )}
        {ask.inert && <div className="mt-3" style={MUTED}>This card needs the live chat to answer.</div>}
      </TemplateBody>
    </div>
  );
}
