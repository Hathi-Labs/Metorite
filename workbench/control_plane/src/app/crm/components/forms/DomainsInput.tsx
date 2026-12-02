"use client";

/**
 * The allowed websites of a form, as chips with an input (CRM-FORMS-UI, task
 * 4934). Enter or a comma adds one. Each entry runs `normaliseDomain` and then
 * `isAllowedDomain`. Empty means any website, and the line says so.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { isAllowedDomain, normaliseDomain } from "../../lib/forms/embedBridge";

export const ANY_SITE_WARNING = "Any website can show this form.";

/** Take the pieces of a typed or pasted value. Pure, so a test can read it. */
export function takeDomains(
  current: readonly string[],
  raw: string,
): { next: string[]; error: string | null } {
  const next = [...current];
  // Split on commas and new lines only: a space inside an entry is a mistake to show, not a second entry.
  for (const piece of raw.split(/[,\n]+/)) {
    const value = normaliseDomain(piece);
    if (!value) continue;
    if (!isAllowedDomain(value)) return { next, error: `"${piece.trim()}" is not a website name. Write it like example.com.` };
    if (!next.includes(value)) next.push(value);
  }
  return { next, error: null };
}

export default function DomainsInput({
  domains,
  onChange,
}: {
  domains: readonly string[];
  onChange: (next: string[]) => void;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  function commit(raw: string) {
    if (!raw.trim()) return;
    const out = takeDomains(domains, raw);
    if (out.error) {
      setError(out.error);
      onChange(out.next);
      return;
    }
    setError(null);
    setText("");
    onChange(out.next);
  }

  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">Websites that may show the form</label>
      {domains.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5" aria-label="Allowed websites">
          {domains.map((d) => (
            <li key={d} className="inline-flex items-center gap-1 rounded-full bg-secondary py-0.5 pl-2.5 pr-1 text-xs text-foreground">
              <span>{d}</span>
              <Button variant="ghost" size="icon-xs" icon="X" aria-label={`Remove ${d}`} onClick={() => onChange(domains.filter((x) => x !== d))} />
            </li>
          ))}
        </ul>
      ) : null}
      <Input
        id={id}
        value={text}
        placeholder="example.com"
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
        className="w-full sm:w-72"
      />
      <p id={`${id}-hint`} className="text-xs text-muted-foreground">
        Press Enter or type a comma to add a website. A start like *.example.com takes every page of it.
      </p>
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
      {domains.length === 0 ? <p className="text-xs font-medium text-warning" role="status">{ANY_SITE_WARNING}</p> : null}
    </div>
  );
}
