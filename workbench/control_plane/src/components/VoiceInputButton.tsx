"use client";

/**
 * The mic of the chat composer (`projects_ai_chat.md` §31, VOX-1, VOX-7 and
 * VOX-9).
 *
 * TAP TO TALK (VOX-9, owner 2026-12-08, task 5641). It replaces hold to talk
 * (task 2501). A tap starts listening, after the browser grants the mic. A
 * second tap stops it, and the box shows "Transcribing…". After speech, 1.5 s
 * of silence stops it by itself, and 8 s with no speech stops it with a
 * notice (`lib/tapToTalk.ts`, `hooks/useVoiceDictation.ts`). A tap while the
 * browser asks for the mic cancels. No state waits on a pointerup: the mic
 * prompt took that pointerup, and the held button stayed on (the Rung 0 bug).
 * Space and Enter click the focused button, as on every button. Escape
 * discards. While it records, a band of three layered sine lines sits in the
 * bar row beside a timer. The draft in the box stays in view, and the box
 * stays mounted. At 120 s the recording stops by itself. The text goes to
 * `onText`, and the composer puts it in the box at the caret, so a second
 * clip appends. A refused mic or a refused clip goes to `onNotice`.
 *
 * It sits beside Attach, inside the composer's form, so every button here is
 * `type="button"` (`lib/chatAttachments.test.ts` fences it, as it fences
 * Attach). The composer reaches `stop` and `cancel` through `ref`, so Enter
 * and Escape in the box act on a recording.
 */
import { useEffect, useImperativeHandle, useRef, type Ref } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import VoiceWave, { usePrefersReducedMotion } from "@/components/VoiceWave";
import { useVoiceDictation } from "@/hooks/useVoiceDictation";
import { LISTENING_TEXT, TAP_TEXT, tapAction } from "@/lib/tapToTalk";
import { formatClock, MAX_SECONDS, type VoiceAvailability, type VoicePhase } from "@/lib/voiceDictation";
import { secondsLeft } from "@/lib/voiceWave";

export interface VoiceControls {
  stop: () => void;
  cancel: () => void;
}

/** The accessible name of the control in each phase. */
export function voiceLabel(phase: VoicePhase): string {
  switch (phase) {
    case "recording":
      return LISTENING_TEXT;
    case "transcribing":
      return "Transcribing";
    case "asking":
      return "Waiting for the microphone. Tap to cancel";
    default:
      return TAP_TEXT;
  }
}

export default function VoiceInputButton({
  availability,
  onText,
  onNotice,
  onPhase,
  className = "",
  ref,
}: {
  availability: VoiceAvailability;
  /** The words for the box. `send` is true when the member ended with a send word. */
  onText: (text: string, opts: { send: boolean }) => void;
  onNotice: (sentence: string | null) => void;
  /** Called when the phase changes, never on a level tick. */
  onPhase?: (phase: VoicePhase) => void;
  /** The tap size, from the composer (`h-8 w-8`, or `h-11 w-11` on a phone). */
  className?: string;
  ref?: Ref<VoiceControls>;
}) {
  const voice = useVoiceDictation({ onText, onNotice });
  const { phase } = voice.state;
  const recording = phase === "recording";
  const transcribing = phase === "transcribing";
  const waiting = phase === "asking" || transcribing;
  const reduced = usePrefersReducedMotion();
  const ringRef = useRef<HTMLSpanElement>(null);

  const { stop, cancel } = voice;
  useImperativeHandle(
    ref,
    () => ({
      stop: () => void stop(),
      cancel: () => cancel(),
    }),
    [stop, cancel],
  );
  useEffect(() => {
    onPhase?.(phase);
  }, [phase, onPhase]);

  // A mouse tap does not focus the button, so Escape reaches the page and
  // not the button. While it asks or listens, a page-level Escape discards.
  const live = recording || phase === "asking";
  useEffect(() => {
    if (!live) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") cancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [live, cancel]);

  // One tap, from a pointer, a key or a screen reader: the same click.
  const tap = () => {
    if (phase === "idle" && !availability.ready) {
      onNotice(availability.message);
      return;
    }
    switch (tapAction(phase)) {
      case "start":
        void voice.start();
        return;
      case "stop":
        void voice.stop();
        return;
      case "cancel":
        voice.cancel();
        return;
      default:
        return;
    }
  };

  const title = recording
    ? "Tap to stop. It stops by itself when you stop talking. End with \"send\" to send. Esc discards."
    : !availability.ready && availability.message
      ? availability.message
      : `${TAP_TEXT}. Talk for up to ${MAX_SECONDS / 60} minutes.`;

  const left = recording ? secondsLeft(voice.elapsed) : null;
  const clock = formatClock(voice.elapsed);

  return (
    // While it records or transcribes, the cluster takes the room that the
    // pickers leave (`basis-0`), so the bar never wraps to a second line.
    <span
      className={waiting || recording ? "flex min-w-fit flex-[3] basis-0 items-center gap-1.5" : "flex shrink-0 items-center gap-1.5"}
      data-chat-voice={phase}
    >
      <span className="relative flex shrink-0">
        {recording && (
          <span
            ref={ringRef}
            aria-hidden="true"
            data-chat-voice-ring=""
            className="pointer-events-none absolute -inset-1 rounded-full border-2 border-primary opacity-30"
          />
        )}
        <Button
          type="button"
          variant={recording ? "primary" : "ghost"}
          size="none"
          radius="keep"
          disabled={transcribing}
          aria-label={voiceLabel(phase)}
          aria-pressed={recording}
          aria-busy={waiting || undefined}
          title={title}
          onClick={tap}
          onKeyDown={(e) => {
            if (e.key === "Escape" && live) {
              e.preventDefault();
              e.stopPropagation();
              voice.cancel();
            }
          }}
          // GL-6: in glass, the mic is a round icon button on the secondary
          // fill, as Attach beside it is. While it records, it is a filled
          // round primary button. The size comes from `className`.
          // Touch: no double-tap zoom, no long-press menu, no text selection.
          style={{ WebkitTouchCallout: "none" }}
          className={`touch-manipulation select-none ${
            recording
              ? "rounded-full"
              : "rounded-lg p-2 glass:rounded-full glass:p-0 glass:bg-secondary glass:text-foreground glass:hover:bg-muted"
          } ${className}`}
        >
          {waiting ? (
            <Icon name="Loader2" size={16} className="animate-spin motion-reduce:animate-none" />
          ) : (
            <Icon name="Mic" size={recording ? 16 : 18} />
          )}
        </Button>
      </span>
      {recording && (
        <>
          <span className="ml-2.5 flex shrink-0 items-center gap-1.5 text-[11px]" data-chat-voice-meter="">
            <span
              className={`font-mono tabular-nums ${left !== null ? "font-semibold text-warning" : "text-foreground"}`}
              aria-label={left !== null ? `Recording, ${clock}, ${left} seconds left` : `Recording, ${clock}`}
            >
              {clock}
            </span>
            {left !== null && (
              <span aria-hidden="true" className="hidden whitespace-nowrap text-warning sm:inline" data-chat-voice-left="">
                {left} s left
              </span>
            )}
          </span>
          <VoiceWave levelRef={voice.levelRef} reduced={reduced} ringRef={ringRef} />
        </>
      )}
      {transcribing && (
        <span role="status" className="truncate text-xs text-muted-foreground" data-chat-voice-status="">
          Transcribing…
        </span>
      )}
    </span>
  );
}
