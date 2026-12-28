"use client";

// One test call on the models that a tier uses now: a decision, a voice clip
// or an image.
//
// 🔴 It proves a tier before an app depends on it. It calls the operator
// routes and never the customer's door, so it uses our own key, and no
// customer pays for it. It writes one audit row.
//
// ⚠️ Each rule is in `lib/decide.ts` and `lib/voiceTry.ts`.

import { type ReactNode, useState } from "react";

import {
  DECIDE_TIER,
  QUESTION_TYPES,
  QUESTION_TYPE_LABEL,
  type CriterionDraft,
  type QuestionType,
  type TryResult,
  costText,
  meteringWarning,
  readTryResult,
  tryBlocker,
  tryBody,
} from "@/lib/decide";
import { type Sent, send } from "@/lib/send";
import {
  DEFAULT_QUESTION,
  IMAGE_TYPES,
  STT_TIER,
  type TranscribeResult,
  VISION_TIER,
  type VisionResult,
  audioForm,
  fileBlocker,
  readTranscribeResult,
  readVisionResult,
  secondsText,
  visionBlocker,
  visionForm,
} from "@/lib/voiceTry";
import { Button, IconButton } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field, SelectField, TextField } from "../ui/Form";
import { Pairs } from "../ui/Layout";
import { Toned } from "../ui/Status";
import s from "./ai.module.css";

type Props = { name: string; onClose: () => void };

export const canTry = (tier: string): boolean => [DECIDE_TIER, STT_TIER, VISION_TIER].includes(tier);

export function TryIt({ tier, ...rest }: Props & { tier: string }) {
  if (tier === DECIDE_TIER) return <TryDecision {...rest} />;
  if (tier === STT_TIER) return <TrySpeech {...rest} />;
  return <TryVision {...rest} />;
}

/** The dialog stays open after an answer, so a person can ask again. An
 *  answer that this page cannot read is an error, and never a blank success. */
async function ask<T>(call: Promise<Sent<unknown>>, read: (raw: unknown) => T | null, show: (r: T | null) => void): Promise<string> {
  show(null);
  const r = await call;
  if (!r.ok) return r.error;
  const answer = read(r.body);
  if (!answer) return `The answer is not readable: ${JSON.stringify(r.body)}`;
  show(answer);
  return "stay";
}

export function TryDecision({ name, onClose }: Props) {
  const [state, setState] = useState("");
  const [type, setType] = useState<QuestionType>("boolean");
  const [instructions, setInstructions] = useState("");
  const [criteria, setCriteria] = useState<CriterionDraft[]>([
    { key: "", text: "" },
    { key: "", text: "" },
  ]);
  const [result, setResult] = useState<TryResult | null>(null);
  const draft = { state, type, instructions, criteria };
  const put = (i: number, next: Partial<CriterionDraft>) => setCriteria(criteria.map((r, j) => (j === i ? { ...r, ...next } : r)));
  return (
    <Dialog
      title="Test"
      target={name}
      act={{
        label: "Ask",
        icon: "test",
        blocked: tryBlocker(draft),
        run: () => ask(send("/api/operator/catalog/decide/try", "POST", tryBody(draft)), readTryResult, setResult),
      }}
      onClose={onClose}
      closeLabel="Close"
    >
      <TextField label="Text" value={state} placeholder="Subject: pumps. Sixteen pumps are late." onChange={(e) => setState(e.target.value)} />
      <Field label="Question" value={instructions} placeholder="Is this a sales email?" onChange={(e) => setInstructions(e.target.value)} />
      <SelectField label="Answer type" value={type} onChange={(e) => setType(e.target.value as QuestionType)}>
        {QUESTION_TYPES.map((t) => (
          <option key={t} value={t}>
            {QUESTION_TYPE_LABEL[t]}
          </option>
        ))}
      </SelectField>
      {/* A yes or no question needs none, and it can have them: the key is
          then true or false. A score takes its levels lowest first. */}
      {criteria.map((r, i) => (
        <div key={i} className={s.criteria}>
          <Field
            label={type === "score" ? `Level ${i + 1}` : `Option ${i + 1}`}
            value={r.key}
            placeholder={type === "boolean" ? (i === 0 ? "true" : i === 1 ? "false" : "") : ""}
            onChange={(e) => put(i, { key: e.target.value })}
          />
          <Field label="Meaning" value={r.text} onChange={(e) => put(i, { text: e.target.value })} />
          <IconButton icon="delete" label={`Remove ${i + 1}`} refused={criteria.length === 1 ? "It is the last one." : null} onClick={() => setCriteria(criteria.filter((_, j) => j !== i))} />
        </div>
      ))}
      <div>
        <Button icon="add" onClick={() => setCriteria([...criteria, { key: "", text: "" }])}>
          {type === "score" ? "Level" : "Option"}
        </Button>
      </div>
      {result && <DecisionResult result={result} />}
    </Dialog>
  );
}

function TrySpeech({ name, onClose }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<TranscribeResult | null>(null);
  return (
    <Dialog
      title="Test"
      target={name}
      act={{
        label: "Listen",
        icon: "test",
        blocked: fileBlocker("audio", file)?.message ?? null,
        run: () => ask(send("/api/operator/catalog/transcribe/try", "POST", audioForm(file as File)), readTranscribeResult, setResult),
      }}
      onClose={onClose}
    >
      <Field
        label="Clip"
        hint="WAV, 60 seconds, 10 MB"
        type="file"
        accept=".wav,audio/wav,audio/x-wav"
        onChange={(e) => {
          setFile(e.target.files?.[0] ?? null);
          setResult(null);
        }}
      />
      {result && (
        <Answer text={result.transcript || "No speech"}>
          <Pairs
            items={[
              ["Length", secondsText(result.seconds)],
              ["Time", `${result.latencyMs} ms`],
              ["Model", result.model],
            ]}
          />
        </Answer>
      )}
    </Dialog>
  );
}

function TryVision({ name, onClose }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<VisionResult | null>(null);
  return (
    <Dialog
      title="Test"
      target={name}
      act={{
        label: "Ask",
        icon: "test",
        blocked: visionBlocker(file, question)?.message ?? null,
        run: () => ask(send("/api/operator/catalog/vision/try", "POST", visionForm(file as File, question)), readVisionResult, setResult),
      }}
      onClose={onClose}
    >
      <Field
        label="Image"
        hint="PNG, JPEG, GIF or WebP, 4 MB"
        type="file"
        accept={IMAGE_TYPES.join(",")}
        onChange={(e) => {
          setFile(e.target.files?.[0] ?? null);
          setResult(null);
        }}
      />
      <Field label="Question" value={question} placeholder={DEFAULT_QUESTION} onChange={(e) => setQuestion(e.target.value)} />
      {result && (
        <Answer text={result.text || "No text"}>
          <Pairs items={callFacts(result)} />
        </Answer>
      )}
    </Dialog>
  );
}

const callFacts = (r: { latencyMs: number; inputTokens: number; outputTokens: number; vendorCostUsd: string | null; model: string }): [string, ReactNode][] => [
  ["Time", `${r.latencyMs} ms`],
  ["Tokens", `${r.inputTokens} in, ${r.outputTokens} out`],
  ["We pay", costText(r.vendorCostUsd)],
  ["Model", r.model],
];

function Answer({ text, children }: { text: string; children: ReactNode }) {
  return (
    <section className={s.part} aria-live="polite">
      <p className={s.answer}>{text}</p>
      {children}
    </section>
  );
}

/** No hook and no state, so `decide.test.ts` renders it. */
export function DecisionResult({ result }: { result: TryResult }) {
  const warning = meteringWarning(result);
  return (
    <Answer text={result.answer}>
      <Pairs items={callFacts(result)} />
      {warning && <Toned tone="warn">{warning}</Toned>}
    </Answer>
  );
}
