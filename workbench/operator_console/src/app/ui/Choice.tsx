"use client";

import { useId, useRef, useState } from "react";

import type { IconName } from "@/lib/icons";
import { Icon } from "./Icon";
import s from "./choice.module.css";

export type Option = { value: string; label: string; line?: string; icon?: IconName };

/** One choice of a few, each with a word and one line. For more than six, use
 *  a `SelectField`. */
export function Choice({
  label,
  options,
  value,
  onChange,
  disabled,
}: {
  label: string;
  options: Option[];
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <fieldset className={s.choice} disabled={disabled}>
      <legend>{label}</legend>
      <div>
        {options.map((o) => (
          <label key={o.value}>
            <input type="radio" name={id} value={o.value} checked={o.value === value} onChange={() => onChange(o.value)} />
            {o.icon && <Icon name={o.icon} />}
            <span>
              <b>{o.label}</b>
              {o.line && <small>{o.line}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export type Pick = { value: string; label: string };
const SHOWN = 6;

/** Some of many: a search, and a chip for each chosen one. */
export function Picker({
  label,
  placeholder,
  all,
  chosen,
  onChange,
}: {
  /** The accessible name: "Add a customer". */
  label: string;
  placeholder: string;
  all: Pick[];
  chosen: Pick[];
  onChange: (next: Pick[]) => void;
}) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const left = all.filter((a) => !chosen.some((c) => c.value === a.value));
  const hits = q ? left.filter((a) => `${a.label} ${a.value}`.toLowerCase().includes(q)) : [];
  // The button that a person pressed goes away. The focus must stay in the
  // panel, or its Escape rule no longer hears the key.
  const box = useRef<HTMLInputElement>(null);
  const add = (p: Pick) => {
    onChange([...chosen, p]);
    setQuery("");
    box.current?.focus();
  };
  const remove = (p: Pick) => {
    onChange(chosen.filter((x) => x.value !== p.value));
    box.current?.focus();
  };
  return (
    <div className={s.picker}>
      <span className={s.search}>
        <Icon name="search" />
        <input
          ref={box}
          type="search"
          value={query}
          aria-label={label}
          placeholder={placeholder}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            e.preventDefault();
            // One hit is clear. With more, a press must choose.
            if (hits.length === 1) add(hits[0]);
          }}
        />
      </span>
      <span className={s.said} role="status">
        {q && (hits.length === 0 ? "No match" : `${hits.length} found`)}
      </span>
      {q && (
        <ul className={s.hits} aria-label="Matches">
          {hits.slice(0, SHOWN).map((h) => (
            <li key={h.value}>
              <button type="button" onClick={() => add(h)}>
                <Icon name="add" />
                <span>{h.label}</span>
                <small>{h.value}</small>
              </button>
            </li>
          ))}
          {hits.length === 0 && <li className={s.none} aria-hidden="true">No match</li>}
          {hits.length > SHOWN && <li className={s.none}>{hits.length - SHOWN} more. Type more letters.</li>}
        </ul>
      )}
      {chosen.length > 0 && (
        <ul className={s.chips} aria-label="Chosen">
          {chosen.map((c) => (
            <li key={c.value}>
              <span>{c.label}</span>
              <button type="button" aria-label={`Remove ${c.label}`} onClick={() => remove(c)}>
                <Icon name="close" size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
