"use client";

/**
 * A short list of words as chips with an input (CRM-M10, tasks 4934 and 4942).
 * Enter or a comma adds one. The allowed websites and the source tags of a form
 * both use it. `take` cleans one entry, or gives null to refuse it.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { SOURCE_RULE, SOURCE_TAG_PATTERN } from "../../lib/forms/editorState";
import { normaliseOrigin } from "../../lib/forms/origins";

export const ANY_SITE_WARNING = "Any website can show this form.";

export type Taken = { next: string[]; error: string | null };

/** Take the pieces of a typed or pasted value. Pure, so a test can read it. */
function takePieces(
  current: readonly string[],
  raw: string,
  clean: (piece: string) => string | null,
  refusal: (piece: string) => string,
): Taken {
  const next = [...current];
  // Split on commas and new lines only: a space inside an entry is a mistake to show, not a second entry.
  for (const piece of raw.split(/[,\n]+/)) {
    if (!piece.trim()) continue;
    const value = clean(piece);
    if (!value) return { next, error: refusal(piece.trim()) };
    if (!next.includes(value)) next.push(value);
  }
  return { next, error: null };
}

export const takeOrigins = (current: readonly string[], raw: string): Taken =>
  takePieces(current, raw, normaliseOrigin, (p) => `"${p}" is not a website address. Write it like www.example.com. It must use https and have no *.`);

export const takeTags = (current: readonly string[], raw: string): Taken =>
  takePieces(current, raw, (p) => (SOURCE_TAG_PATTERN.test(p.trim().toLowerCase()) ? p.trim().toLowerCase() : null), (p) => `"${p}" is not a tag. ${SOURCE_RULE}`);

export default function ChipsInput({
  label,
  listLabel,
  values,
  onChange,
  take,
  placeholder,
  hint,
  emptyWarning,
}: {
  label: string;
  /** The accessible name of the list of chips. */
  listLabel: string;
  values: readonly string[];
  onChange: (next: string[]) => void;
  take: (current: readonly string[], raw: string) => Taken;
  placeholder: string;
  hint: string;
  emptyWarning?: string;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  function commit(raw: string) {
    if (!raw.trim()) return;
    const out = take(values, raw);
    setError(out.error);
    if (!out.error) setText("");
    onChange(out.next);
  }

  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">{label}</label>
      {values.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5" aria-label={listLabel}>
          {values.map((v) => (
            <li key={v} className="inline-flex max-w-full items-center gap-1 rounded-full bg-secondary py-0.5 pl-2.5 pr-1 text-xs text-foreground">
              <span className="min-w-0 break-all">{v}</span>
              <Button variant="ghost" size="icon-xs" icon="X" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))} />
            </li>
          ))}
        </ul>
      ) : null}
      <Input
        id={id}
        value={text}
        placeholder={placeholder}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${id}-hint`}
        onChange={(e) => {
          const v = e.target.value;
          if (v.includes(",")) commit(v);
          else {
            setText(v);
            setError(null);
          }
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit(text);
          }
        }}
        onBlur={() => commit(text)}
        className="w-full @md:w-72"
      />
      <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
      {values.length === 0 && emptyWarning ? <p className="text-xs font-medium text-warning" role="status">{emptyWarning}</p> : null}
    </div>
  );
}
