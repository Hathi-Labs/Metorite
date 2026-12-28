"use client";

import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

import { Icon } from "./Icon";
import s from "./ui.module.css";

type Shared = { label: string; hint?: ReactNode; error?: string | null };

function Wrap({ id, label, hint, error, children }: Shared & { id: string; children: ReactNode }) {
  return (
    <div className={s.field}>
      <label htmlFor={id}>{label}</label>
      {children}
      {error ? (
        <span id={`${id}-n`} className={s["text-danger"]}>
          {error}
        </span>
      ) : (
        hint && (
          <span id={`${id}-n`} className={s["text-muted"]}>
            {hint}
          </span>
        )
      )}
    </div>
  );
}

const about = (id: string, p: Shared) => ({
  id,
  "aria-invalid": p.error ? true : undefined,
  "aria-describedby": p.error || p.hint ? `${id}-n` : undefined,
});

/** A label over an input. The label has at most three words. */
export function Field({ label, hint, error, ...rest }: Shared & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  const p = { label, hint, error };
  return (
    <Wrap id={id} {...p}>
      <input {...rest} {...about(id, p)} />
    </Wrap>
  );
}

export function SelectField({
  label,
  hint,
  error,
  children,
  ...rest
}: Shared & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  const p = { label, hint, error };
  return (
    <Wrap id={id} {...p}>
      <select {...rest} {...about(id, p)}>
        {children}
      </select>
    </Wrap>
  );
}

export function TextField({ label, hint, error, ...rest }: Shared & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  const p = { label, hint, error };
  return (
    <Wrap id={id} {...p}>
      <textarea rows={3} {...rest} {...about(id, p)} />
    </Wrap>
  );
}

/** The search box of a `Bar`. */
export function Filter({
  value,
  onChange,
  label,
  placeholder = "Filter",
}: {
  value: string;
  onChange: (v: string) => void;
  /** The accessible name: "Filter customers". */
  label: string;
  placeholder?: string;
}) {
  return (
    <span className={s.filter}>
      <Icon name="search" />
      <input
        type="search"
        value={value}
        aria-label={label}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </span>
  );
}

/** One quick filter, with its count. */
export function Chip({
  children,
  on,
  count,
  onClick,
}: {
  children: ReactNode;
  on: boolean;
  count?: number;
  onClick: () => void;
}) {
  return (
    <button type="button" className={s.chip} aria-pressed={on} onClick={onClick}>
      {children}
      {count !== undefined && <i>{count}</i>}
    </button>
  );
}
