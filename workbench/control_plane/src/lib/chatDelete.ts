// ── The question before a chat goes (WS-60 AM-10 item 8, D162.8) ────────────
//
// Every place that deletes a chat asks through `askDeleteChat`.
//
// With the artifact registry OFF the delete removes the chat's files. The
// browser asks at once, in the words of the place, and no request goes out.
//
// With it ON the delete keeps the files. `components/ChatDeleteDialog` asks at
// once, and fills in the count when it arrives. One question is open at a
// time, so a second press opens no second one.

import { useSyncExternalStore } from "react";

import { chatFilesStay } from "@/lib/shell/shellPrefs";

export interface DeleteAsk {
  chatId: string;
  onYes: () => void;
}

let asked: DeleteAsk | null = null;
const listeners = new Set<() => void>();

function setAsked(next: DeleteAsk | null): void {
  asked = next;
  listeners.forEach((l) => l());
}

/** Ask the member, and call `onYes` when they say yes. *asBefore* is the
 *  question while the registry is off. */
export function askDeleteChat(chatId: string, asBefore: string, onYes: () => void): void {
  if (!chatFilesStay()) {
    if (window.confirm(asBefore)) onYes();
    return;
  }
  if (asked === null) setAsked({ chatId, onYes });
}

/** The member's answer to the open question. */
export function answerDeleteChat(yes: boolean): void {
  const open = asked;
  setAsked(null);
  if (yes) open?.onYes();
}

/** Live: the open question, or `null`. */
export function useDeleteAsk(): DeleteAsk | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => {
        listeners.delete(l);
      };
    },
    () => asked,
    () => null,
  );
}

/** Tests only: the open question. */
export function __askedForTests(): DeleteAsk | null {
  return asked;
}

/** How many files of a chat stay after its delete, and how many go. */
export interface ChatFiles {
  stay: number;
  go: number;
}

/** The most rows one read of the registry gives. */
const PAGE = 200;
/** How long the dialog waits for the count. It is open before that. */
const WAIT_MS = 5_000;

/** The count from the registry, or `null` with no answer. The gateway says of
 *  each row whether it stays (`chat_keep.stays`), and the delete does so. */
export async function chatFiles(chatId: string): Promise<ChatFiles | null> {
  try {
    const res = await fetch(`/api/artifacts?session_id=${encodeURIComponent(chatId)}&limit=${PAGE}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(WAIT_MS),
    });
    if (!res.ok) return null;
    const { rows } = (await res.json()) as { rows?: unknown };
    if (!Array.isArray(rows)) return null;
    const stay = rows.filter((r) => (r as { stays?: unknown } | null)?.stays === true).length;
    return { stay, go: rows.length - stay };
  } catch {
    return null;
  }
}

/** The words under "Delete this chat?": nothing for a chat with no file. With
 *  no answer of the registry they give no number. */
export function deleteWords(files: ChatFiles | null): string {
  if (!files) return "Its files stay in Files.";
  const full = files.stay + files.go >= PAGE;
  const said: string[] = [];
  if (files.stay === 1 && !full) said.push("Its 1 file stays in Files.");
  else if (files.stay > 0) said.push(`Its ${files.stay}${full ? "+" : ""} files stay in Files.`);
  if (files.go === 1) said.push("1 file goes, because its name is hidden or secret.");
  else if (files.go > 0) said.push(`${files.go} files go, because their names are hidden or secret.`);
  return said.join(" ");
}
