/**
 * Move a typed message to a new chat (`chat_organization.md` §7.4, CO-19a).
 *
 * The member presses Ctrl+Shift+Enter (Cmd+Shift+Enter on a Mac) in the
 * message box. The shell asks the ONE continue route for a new chat in move
 * mode (`requestContinue(id, fetch, { mode: "move" })`), opens it, and sends
 * the words and the files there through the `autoSend` path. The old chat
 * stays as it was. Enter never moves a message.
 *
 * The second chance (§7.3): the member's newest message has "Move to a new
 * chat" in its menu, but only when its reply made no write. The act removes
 * the turn with the existing undo (`POST .../supersede`), then moves the
 * same words. A reply that wrote, or that this file cannot read as a read,
 * hides the entry, so a move never repeats a write.
 *
 * `CHAT_MOVE_ORGS` gates the route, and `/auth/me/shell` says `chat_move`
 * (`shellPrefs.ts`, `chatMoveAllowed`). With the flag off the dock passes no
 * move to the chat, and nothing changes.
 *
 * Pure apart from the one fetch. Fence (R7): `chatMove.test.ts`.
 */
import { isEvidenceTool } from "@/lib/chatPlacement";
import { parseUploadNote } from "@/lib/chatUpload";

/**
 * CO-19b: how the member asked for the move. `key` is Ctrl+Shift+Enter,
 * `menu` is the entry of the newest message, and `offer` is the offer line
 * (`lib/chatMoveOffer.ts`). The body carries the code, and the gateway logs
 * it on `chat.moved` (`move_via`). The gateway takes only these three.
 */
export const MOVE_VIA = ["key", "menu", "offer"] as const;
export type MoveVia = (typeof MOVE_VIA)[number];

/** Is *value* one of the `MOVE_VIA` codes? */
export function isMoveVia(value: unknown): value is MoveVia {
  return typeof value === "string" && (MOVE_VIA as readonly string[]).includes(value);
}

/** The words of the menu entry. */
export const MOVE_LABEL = "Move to a new chat";

/** The shortcut, as the composer hint says it. */
export const MOVE_SHORTCUT = "Ctrl+Shift+Enter";

/** What the member reads when the move did not happen. */
export const MOVE_COPY = {
  /** 404: the flag is off for the org, or the chat is not open to the member. */
  closed: "This message cannot move to a new chat now.",
  /** 503, a fault and a network failure: nothing was made, so a retry is safe. */
  retry: "The new chat did not open. Try again in a moment.",
  /** A chip with no file in hand (a chip of an edit) cannot travel. */
  files: "Remove the attached files, or send here, to move this message.",
  /** A file still uploads. */
  uploading: "A file still uploads. Try again when it is ready.",
  /** The undo of the old turn was refused. The old chat keeps the turn. */
  undo: "This message could not leave this chat. It stays here.",
} as const;

/** The short plain words for a refused status of the move. */
export function moveCopy(status: number): string {
  return status === 404 ? MOVE_COPY.closed : MOVE_COPY.retry;
}

/**
 * Does this key press move the message? Only Enter with Shift and Ctrl, or
 * with Shift and Cmd. Plain Enter, Shift+Enter and Ctrl+Enter never move.
 * The Enter that ends an IME composition never moves.
 */
export function moveKey(e: {
  key: string;
  shiftKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  isComposing?: boolean;
}): boolean {
  if (e.key !== "Enter" || e.isComposing) return false;
  return !!e.shiftKey && !!(e.ctrlKey || e.metaKey) && !e.altKey;
}

/**
 * The custom events of a turn that can stand for a write or a card that the
 * member answered: an approval, a question, a form, a tool of the browser. A
 * reply that holds one hides the entry.
 */
const CARD_EVENTS: ReadonlySet<string> = new Set([
  "confirmation_requested",
  "user_input_requested",
  "elicitation_requested",
  "generative_ui",
  "genui_panel_action",
  "frontend_tool",
]);

interface MoveTurn {
  id: string;
  role: string;
  streaming?: boolean;
  toolEvents?: ReadonlyArray<{ name: string }>;
  customEvents?: ReadonlyArray<{ name: string }>;
}

/**
 * Rule E: does the member's message *messageId* offer "Move to a new chat"?
 *
 * Only for the member's newest message (`newestId`, the id that offers Edit),
 * only after the reply ended, and only when every turn after it made no
 * write. A tool that is not a known read (`isEvidenceTool`) counts as a
 * write, and so does an approval or a question card. An artifact comes from a
 * write tool, so it counts too. A message with no reply hides it. When the rule cannot tell, the entry hides.
 */
export function moveOffered(a: {
  messages: ReadonlyArray<MoveTurn>;
  messageId: string;
  newestId: string | null;
  runActive: boolean;
}): boolean {
  if (a.runActive || !a.newestId || a.messageId !== a.newestId) return false;
  const at = a.messages.findIndex((m) => m.id === a.messageId);
  if (at < 0 || a.messages[at].role !== "user") return false;
  const after = a.messages.slice(at + 1);
  // No reply yet: a run that the browser does not see may still write.
  if (!after.some((m) => m.role === "assistant")) return false;
  for (const m of after) {
    if (m.streaming) return false;
    if ((m.toolEvents ?? []).some((t) => !isEvidenceTool(t.name))) return false;
    if ((m.customEvents ?? []).some((c) => CARD_EVENTS.has(c.name) || /artifact/i.test(c.name))) {
      return false;
    }
  }
  return true;
}

/**
 * The words that a sent message moves with. A message with files gives none, so
 * it offers no move: the files of the old chat never travel (§7.4 item 6), and
 * the undo removes the turn that names them.
 */
export function moveWords(content: string): string {
  return parseUploadNote(content) ? "" : content.trim();
}

/** The ids that leave the screen when the undo removes the turn of *messageId*. */
export function dropFrom(messages: ReadonlyArray<{ id: string }>, messageId: string): Set<string> {
  const at = messages.findIndex((m) => m.id === messageId);
  return new Set(at < 0 ? [] : messages.slice(at).map((m) => m.id));
}

/**
 * Remove the member's newest turn with the existing undo, before its words
 * move. Never throws. The body names the message only: the server reads the
 * member and the org from the session.
 */
export async function requestSupersede(
  sessionId: string,
  messageId: string,
  fetchImpl: typeof fetch = fetch,
): Promise<{ ok: true } | { ok: false; status: number }> {
  try {
    const res = await fetchImpl(`/api/chat/sessions/${encodeURIComponent(sessionId)}/supersede`, {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ superseded_id: messageId }),
    });
    return res.status === 200 ? { ok: true } : { ok: false, status: res.status };
  } catch {
    return { ok: false, status: 503 };
  }
}
