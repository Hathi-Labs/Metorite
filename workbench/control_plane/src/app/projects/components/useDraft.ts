/**
 * A field that saves when the member leaves it, as the description does.
 *
 * The rule of this hook is that typed text is never lost:
 *
 * - A blur or Enter during a save is remembered. The newer text is saved after
 *   the save that runs.
 * - A field that goes away with unsaved text saves it then.
 * - A refusal keeps the text. A focus that moves away never sends it again, so
 *   it never writes over the change of another person. Only Save does.
 * - A refusal that arrives after the field is gone goes to `onLost`.
 *
 * The draft keeps the saved text that it started from.
 */
import { useCallback, useEffect, useRef, useState } from "react";

export interface DraftSendResult {
  /** The refusal in plain words, or null when it saved. */
  message: string | null;
  /** The text that the server holds now. */
  next: string;
}

interface Draft {
  text: string;
  base: string;
}

export function useDraft(
  saved: string,
  send: (text: string, base: string) => Promise<DraftSendResult>,
  onLost: (text: string, message: string) => void,
) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Refs hold the newest values, because a save outlives many renders.
  const held = useRef<Draft | null>(null);
  const refused = useRef<string | null>(null);
  const running = useRef(false);
  const again = useRef(false);
  const left = useRef(false);
  const run = useRef<Promise<void>>(Promise.resolve());
  const now = useRef({ saved, send, onLost });
  useEffect(() => {
    now.current = { saved, send, onLost };
  });

  const put = useCallback((next: Draft | null) => {
    held.current = next;
    setDraft(next);
  }, []);
  const fail = useCallback((message: string | null) => {
    refused.current = message;
    setError(message);
  }, []);

  const sendAll = useCallback(async () => {
    running.current = true;
    setSaving(true);
    let server = now.current.saved;
    try {
      do {
        again.current = false;
        const from = held.current;
        if (!from) break;
        const typed = from.text.trim();
        // The member changed nothing, or typed what the server holds.
        if (typed === from.base.trim() || typed === server.trim()) {
          put(null);
          fail(null);
          break;
        }
        const { message, next } = await now.current.send(from.text, from.base);
        const latest = held.current;
        if (message) {
          fail(message);
          if (latest) put({ text: latest.text, base: next });
          if (left.current) now.current.onLost(latest?.text ?? from.text, message);
          break;
        }
        fail(null);
        server = next;
        if (!latest || latest.text === from.text) {
          put(null);
          break;
        }
        // The member typed more while the save ran: keep the newer text.
        put({ text: latest.text, base: next });
      } while (again.current || left.current);
    } finally {
      running.current = false;
      setSaving(false);
    }
  }, [put, fail]);

  /** The save that runs, or a new one. It ends when the text is sent. */
  const commit = useCallback(() => {
    if (running.current) again.current = true;
    else run.current = sendAll();
    return run.current;
  }, [sendAll]);

  /**
   * Sends the text that is not saved yet, for an act that ends this field.
   * Nothing to send gives undefined. A refused text is never sent again here.
   * The answer is false when the server refuses the text now.
   */
  const flush = useCallback(() => {
    if (!running.current && (!held.current || refused.current)) return undefined;
    return commit().then(() => !refused.current);
  }, [commit]);

  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
      const unsent = held.current;
      if (!unsent) return;
      if (!refused.current) {
        void commit();
      } else if (unsent.text.trim() !== unsent.base.trim()) {
        now.current.onLost(unsent.text, refused.current);
      }
    };
  }, [commit]);

  return {
    value: draft?.text ?? saved,
    error,
    saving,
    /** The member typed something that is not saved yet. */
    dirty: draft !== null,
    change: (text: string) => put({ text, base: held.current?.base ?? now.current.saved }),
    blur: () => {
      if (!refused.current) void commit();
    },
    commit: () => void commit(),
    flush,
    discard: () => {
      put(null);
      fail(null);
    },
  };
}
