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
 * then sets `aria-invalid`, `aria-describedby` and `data-refused`, and `globals.css` gives a field with `data-refused` the danger border. The text is clipped at `maxChars` code points while the member types, so a typed text is never refused for its length.
 */
import { useEffect, useState } from "react";

import { Input } from "@/components/ui/Input";
import { clipCodePoints, fieldMaxLength } from "@/lib/studio/codePoints";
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
          // Clip at the cap in code points, as the model counts, but never in the middle of an IME
          // composition. The browser cap above is only the net, and it is twice the cap.
          const composing = (e.nativeEvent as InputEvent).isComposing === true;
          setText(maxChars !== undefined && !composing ? clipCodePoints(e.target.value, maxChars) : e.target.value);
          onEdit?.();
        }} onBlur={commit}
        onKeyDown={(e) => { if (e.key === "Escape") setText(null); }} />
    </form>
  );
}
