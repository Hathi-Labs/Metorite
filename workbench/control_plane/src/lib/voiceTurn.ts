/**
 * A member's turn that a voice note made (`whatsapp_assistant_channel.md`
 * §20.3, task 6804).
 *
 * The member spoke on WhatsApp. The server records the turn as "Voice note",
 * and then it writes the words in its place, with the custom event `voice`.
 * So the words of such a turn come from the server, also when they are
 * shorter than the text that this page holds.
 *
 * The server twin is `VOICE_EVENT` in
 * `apps/services/gateway/gateway/routes/chat.py`. No right rests on this event.
 *
 * Pure. Fence (R7): `voiceTurn.test.ts`.
 */

export const VOICE_EVENT = "voice";

/** The small label above the words. */
export const VOICE_LABEL = "Voice note";

/** Whether a machine wrote the words of this turn from a voice note. */
export function voiceTurnOf(message: {
  role: string;
  customEvents?: ReadonlyArray<{ name: string; value: unknown }>;
}): boolean {
  return message.role === "user" &&
    (message.customEvents ?? []).some((e) => e.name === VOICE_EVENT);
}
