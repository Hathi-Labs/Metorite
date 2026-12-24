"use client";

/**
 * The chat's voice input (`projects_ai_chat.md` §31, VOX-1): the mic's state,
 * the recording and the one request of a clip.
 *
 * `lib/voiceDictation.ts` holds the rules, `lib/audioCapture.ts` records, and
 * `components/VoiceInputButton.tsx` draws the control. The transcript goes to
 * `onText`, and the composer puts it in the box.
 *
 * VOX-9 (tap to talk, task 5641): the meter feeds `listenStep`. After speech,
 * 1.5 s of silence stops the recording, and 8 s with no speech stops it with
 * no clip. A transcript that ends with a send word reaches `onText` with
 * `send: true`, and the composer sends it through its one submit.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { startPcmCapture, type PcmCapture } from "@/lib/audioCapture";
import { listenStart, listenStep, listenVerdict, NOTHING_HEARD, parseSendWord, type ListenState } from "@/lib/tapToTalk";
import { useCachedResource } from "@/lib/useCachedResource";
import {
  answerSentence,
  availabilityOf,
  elapsedSeconds,
  HIDDEN,
  IDLE,
  MAX_CLIP_BYTES,
  micRefusalSentence,
  mustStop,
  NO_ANSWER,
  NO_WORDS,
  TOO_LONG,
  VOICE_PATH,
  voiceReducer,
  type VoiceAvailability,
  type VoiceState,
} from "@/lib/voiceDictation";

/** The size of the RIFF header that `encodeWav` writes. */
const WAV_HEADER_BYTES = 44;

/** Read whether the composer shows the mic. The read cache keeps it, so a
 *  second chat on the page asks nothing. */
async function readAvailability(): Promise<VoiceAvailability> {
  const res = await fetch("/api/agent/transcribe", { cache: "no-store" });
  const body = await res.json().catch(() => null);
  return availabilityOf(res.status, body);
}

/** The mic's state for this member. Hidden until the read answers. */
export function useVoiceAvailability(): VoiceAvailability {
  const res = useCachedResource<VoiceAvailability>(VOICE_PATH, readAvailability, { ttl: 60_000 });
  return res.data ?? HIDDEN;
}

/** Send one clip. The answer is the text, or the sentence of a refusal. */
export async function postClip(clip: Blob): Promise<{ text: string } | { error: string }> {
  if (clip.size > MAX_CLIP_BYTES) return { error: TOO_LONG };
  // A WAV header and no sound: nothing to send, and nothing to bill.
  if (clip.size <= WAV_HEADER_BYTES) return { text: "" };
  const form = new FormData();
  form.append("file", clip, "clip.wav");
  let res: Response;
  try {
    res = await fetch("/api/agent/transcribe", { method: "POST", body: form });
  } catch {
    return { error: NO_ANSWER };
  }
  const body = (await res.json().catch(() => null)) as { text?: unknown } | null;
  if (!res.ok) return { error: answerSentence(res.status, body) };
  return { text: typeof body?.text === "string" ? body.text : "" };
}

export interface VoiceDictation {
  state: VoiceState;
  /** Whole seconds of the recording that runs. */
  elapsed: number;
  /**
   * The raw level of the mic, 0..1, written on each audio block. It is a ref
   * and not state, so a block costs no render. The drawing reads it on each
   * animation frame.
   */
  levelRef: { current: number };
  start: () => Promise<void>;
  /** Stop and transcribe. A second call does nothing. */
  stop: () => Promise<void>;
  /** Stop and keep nothing. */
  cancel: () => void;
}

export function useVoiceDictation(opts: {
  /** The words for the box. `send` is true when the member ended with a send word. */
  onText: (text: string, opts: { send: boolean }) => void;
  onNotice: (sentence: string | null) => void;
}): VoiceDictation {
  const [state, dispatch] = useReducer(voiceReducer, IDLE);
  const [now, setNow] = useState(0);
  const capture = useRef<PcmCapture | null>(null);
  const levelRef = useRef(0);
  // What the meter heard in this recording (VOX-9). Null outside a recording.
  const listen = useRef<ListenState | null>(null);
  // Each start and each cancel moves this on, so a mic grant that arrives
  // after a cancel is dropped and records nothing.
  const attempt = useRef(0);
  const mounted = useRef(true);
  const stateRef = useRef(state);
  const handlers = useRef(opts);
  useEffect(() => {
    stateRef.current = state;
    handlers.current = opts;
  });

  const start = useCallback(async () => {
    if (stateRef.current.phase !== "idle") return;
    const mine = ++attempt.current;
    stateRef.current = { ...stateRef.current, phase: "asking" };
    dispatch({ type: "press" });
    handlers.current.onNotice(null);
    try {
      const handle = await startPcmCapture({
        onLevel: (level) => {
          levelRef.current = level;
          if (listen.current) listen.current = listenStep(listen.current, level, Date.now());
        },
      });
      if (!mounted.current || mine !== attempt.current) {
        handle.cancel();
        return;
      }
      capture.current = handle;
      const at = Date.now();
      listen.current = listenStart(at);
      setNow(at);
      dispatch({ type: "granted", at });
    } catch (err) {
      if (mine !== attempt.current) return;
      dispatch({ type: "refused" });
      handlers.current.onNotice(micRefusalSentence(err));
    }
  }, []);

  const stop = useCallback(async () => {
    const handle = capture.current;
    if (!handle) return;
    capture.current = null;
    listen.current = null;
    levelRef.current = 0;
    const clip = handle.stop();
    dispatch({ type: "stop" });
    const out = await postClip(clip);
    if (!mounted.current) return;
    dispatch({ type: "done" });
    if ("error" in out) handlers.current.onNotice(out.error);
    else if (!out.text.trim()) handlers.current.onNotice(NO_WORDS);
    else {
      const said = parseSendWord(out.text);
      // Only a send word, and no other words: nothing goes in the box, and
      // nothing is sent.
      if (said.text) handlers.current.onText(said.text, { send: said.send });
    }
  }, []);

  const cancel = useCallback(() => {
    attempt.current++;
    capture.current?.cancel();
    capture.current = null;
    listen.current = null;
    levelRef.current = 0;
    dispatch({ type: "cancel" });
  }, []);

  // The clock of a recording, its stop at 120 s, and the VOX-9 stops: a
  // silence after speech, or no speech at all.
  useEffect(() => {
    if (state.phase !== "recording") return;
    const id = setInterval(() => {
      const t = Date.now();
      setNow(t);
      if (mustStop(stateRef.current, t)) {
        void stop();
        return;
      }
      const heard = listen.current;
      if (!heard) return;
      const verdict = listenVerdict(heard, t);
      if (verdict === "stop") void stop();
      else if (verdict === "nothing") {
        cancel();
        handlers.current.onNotice(NOTHING_HEARD);
      }
    }, 250);
    return () => clearInterval(id);
  }, [state.phase, stop, cancel]);

  // A chat that unmounts mid-recording keeps nothing and frees the mic.
  useEffect(() => {
    mounted.current = true;
    return () => {
      // A grant that arrives after this reads `mounted` and records nothing.
      mounted.current = false;
      capture.current?.cancel();
      capture.current = null;
    };
  }, []);

  return { state, elapsed: elapsedSeconds(state, now), levelRef, start, stop, cancel };
}
