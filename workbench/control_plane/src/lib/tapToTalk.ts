/**
 * Tap to talk (VOX-9, owner 2026-12-08, task 5641). It replaces hold to talk
 * (VOX-7, task 2501).
 *
 * A tap on the chat mic starts listening, and a second tap stops it. After
 * the meter hears speech, a silence of `SILENCE_MS` stops it by itself. When
 * the meter hears no speech for `NOTHING_HEARD_MS`, it stops and sends no
 * clip. A transcript that ends with a send word ("send", "bhejo") sends the
 * message.
 *
 * This file holds the pure rules, so a vitest with no DOM can test them.
 * `hooks/useVoiceDictation.ts` feeds the meter into `listenStep`, and
 * `components/VoiceInputButton.tsx` maps a tap to `tapAction`.
 */
import type { VoicePhase } from "@/lib/voiceDictation";

/** The words of the idle button: its name and its title. */
export const TAP_TEXT = "Tap to talk";
/** The name of the button while it listens. */
export const LISTENING_TEXT = "Listening. Tap to stop";
/** The notice when the meter heard no speech. */
export const NOTHING_HEARD = "I didn't hear anything. Tap the mic to try again.";

/**
 * A meter level at or above this is speech. The level is the RMS of a block
 * times three (`levelOf` in `lib/audioCapture.ts`). With the browser's noise
 * suppression on, a quiet room reads about 0.01, and normal speech reads 0.1
 * to 0.6.
 */
export const SPEECH_LEVEL = 0.08;
/** This much loud sound, in total, counts as speech. A click or a cough is less. */
export const SPEECH_MIN_MS = 250;
/** After speech, this much silence stops the recording. */
export const SILENCE_MS = 1500;
/** With no speech for this long after the start, the recording stops and sends nothing. */
export const NOTHING_HEARD_MS = 8000;
/** One meter block is about 85 ms (4096 samples at 48 kHz). A longer gap counts as this. */
const MAX_BLOCK_MS = 200;

/** What the meter heard so far in one recording. */
export interface ListenState {
  startedAt: number;
  /** The time of the last meter block. */
  lastAt: number;
  /** The total time of the loud blocks. */
  loudMs: number;
  /** The time of the last loud block, or null before the first. */
  lastLoudAt: number | null;
}

export function listenStart(at: number): ListenState {
  return { startedAt: at, lastAt: at, loudMs: 0, lastLoudAt: null };
}

/** Add one meter block. */
export function listenStep(state: ListenState, level: number, at: number): ListenState {
  const block = Math.max(0, Math.min(MAX_BLOCK_MS, at - state.lastAt));
  if (level < SPEECH_LEVEL) return { ...state, lastAt: at };
  return { ...state, lastAt: at, loudMs: state.loudMs + block, lastLoudAt: at };
}

/** Did the meter hear speech, and not only a click? */
export function heardSpeech(state: ListenState): boolean {
  return state.loudMs >= SPEECH_MIN_MS;
}

export type ListenVerdict =
  /** Keep listening. */
  | "go"
  /** Speech, then a silence: stop and transcribe. */
  | "stop"
  /** No speech at all: stop, and send no clip. */
  | "nothing";

/** What the recording does now. */
export function listenVerdict(state: ListenState, now: number): ListenVerdict {
  if (heardSpeech(state)) {
    const since = state.lastLoudAt ?? state.startedAt;
    return now - since >= SILENCE_MS ? "stop" : "go";
  }
  return now - state.startedAt >= NOTHING_HEARD_MS ? "nothing" : "go";
}

export type TapAction = "start" | "stop" | "cancel" | "none";

/**
 * What a tap does in each phase. Only "transcribing" ignores a tap, and the
 * button is disabled then. A tap while the browser asks for the mic cancels,
 * so a prompt that never answers cannot hold the button.
 */
export function tapAction(phase: VoicePhase): TapAction {
  switch (phase) {
    case "idle":
      return "start";
    case "asking":
      return "cancel";
    case "recording":
      return "stop";
    default:
      return "none";
  }
}

/**
 * The send words, longest first. Each one must be the last words of the
 * transcript. The Devanagari forms are there because the speech model can
 * write Hindi in its own script.
 */
export const SEND_WORDS = ["send message", "send it", "send now", "send", "bhej do", "bhejo", "भेज दो", "भेजो"] as const;

/** The punctuation that may follow a send word. */
const TRAIL = /[\s.,!?;:।…-]+$/u;
/** A send word must start the transcript or follow one of these. Not a
 *  hyphen: "re-send" is one word, and it does not send. */
const LEAD_SEP = /[\s.,!?;:।…]/u;

/**
 * Split a transcript into the words to put in the box and whether to send.
 * "Tell him the file is ready. Send." gives the words "Tell him the file is
 * ready." and a send. "Tell him to send the file" gives no send, because
 * "send" is not the last word. When only a send word was said, the text is
 * empty, and the caller sends nothing.
 */
export function parseSendWord(transcript: string): { text: string; send: boolean } {
  // Collapse the spaces first, so the lower-case copy has the same indices.
  const flat = transcript.replace(/\s+/gu, " ").replace(TRAIL, "");
  const lower = flat.toLowerCase();
  for (const word of SEND_WORDS) {
    if (!lower.endsWith(word)) continue;
    const at = lower.length - word.length;
    if (at > 0 && !LEAD_SEP.test(lower[at - 1])) continue;
    const text = flat.slice(0, at).replace(/[\s,;:-]+$/u, "").trim();
    return { text, send: true };
  }
  return { text: transcript.trim(), send: false };
}
