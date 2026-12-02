"use client";

/**
 * A text control that commits on blur and on Enter (STU-G3c fix 1). While the member types, the
 * raw text stays in this control, so a space between two words is kept. The page gets the trimmed
 * text once, when the member leaves the field or presses Enter (`commitText`). Escape puts the stored
 * value back. While the text differs from the stored value, the control tells the page (`pendingText`),
 * so the bar shows "Unsaved changes" and the leave guard is on.
 *
 * STU-AF7f (task 4865): `maxChars` is a cap in code points, as the model counts. The field then
 * takes `fieldMaxLength(maxChars)` UTF-16 units, so it is never stricter than the model, and the
 * model refuses a longer text with its sentence. `invalid` is the id of that sentence. The field
 * clips what the member types (`typedText`) and what an IME composes (`compositionend`). The field
 * then sets `aria-invalid`, `aria-describedby` and `data-refused`, and `globals.css` gives a field with `data-refused` the danger border. The text is clipped at `maxChars` code points as the member types.
 */
import { useEffect, useState } from "react";

import { Input } from "@/components/ui/Input";
import { clipCodePoints, fieldMaxLength, typedText } from "@/lib/studio/codePoints";
import { commitText } from "@/lib/studio/draftEdit";
import { usePendingText } from "@/lib/studio/pendingText";

export default function CommitInput({ label, value, placeholder, className, disabled, maxLength = 120, maxChars, invalid, onCommit, onEdit }: {
  label: string; value: string; placeholder?: string; className?: string; disabled?: boolean; maxLength?: number;
  /** The cap of the model in code points. It replaces `maxLength`. */
  maxChars?: number;
  /** The id of the sentence that refused the last text, or undefined when nothing is refused. */
  invalid?: string;
  onCommit: (text: string) => void;
  /** Called on each key that changes the text, so a caller can drop a stale message. */
  onEdit?: () => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const report = usePendingText();
  const pending = text !== null && commitText(value, text) !== null;
  useEffect(() => {
    if (!pending || !report) return;
    report(1);
    return () => report(-1);
  }, [pending, report]);
  const commit = () => {
    if (text === null) return;
    const next = commitText(value, text);
    setText(null);
    if (next !== null) onCommit(next);
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); commit(); }} className="contents">
      <Input inputSize="sm" className={className} aria-label={label} value={text ?? value} placeholder={placeholder}
        maxLength={maxChars === undefined ? maxLength : fieldMaxLength(maxChars)} disabled={disabled}
        aria-invalid={invalid ? true : undefined} aria-describedby={invalid} data-refused={invalid ? "true" : undefined}
        onChange={(e) => {
          if (maxChars === undefined) { setText(e.target.value); onEdit?.(); return; }
          const el = e.currentTarget;
          const prev = text ?? value;
          const composing = (e.nativeEvent as InputEvent).isComposing === true;
          const next = typedText(prev, el.value, maxChars, composing);
          // A refused key puts the caret back where it was, after the browser moved it to the end.
          if (next === prev && el.value !== prev) {
            const caret = Math.max(0, (el.selectionStart ?? prev.length) - (el.value.length - prev.length));
            setTimeout(() => el.setSelectionRange(caret, caret), 0);
          }
          setText(next);
          onEdit?.();
        }}
        onCompositionEnd={(e) => { if (maxChars !== undefined) setText(clipCodePoints(e.currentTarget.value, maxChars)); }}
        onBlur={commit}
        onKeyDown={(e) => { if (e.key === "Escape") setText(null); }} />
    </form>
  );
}
