import { statusShape, type StatusTone } from "@/lib/tone";
import s from "./ui.module.css";

/** A state: a shape and a word. Never a pill, never a colour alone. */
export function Status({ tone, children }: { tone: StatusTone; children: React.ReactNode }) {
  return (
    <span className={s.status}>
      <i className={`${s[statusShape(tone)]} ${s[`tone-${tone}`] ?? ""}`} aria-hidden="true" />
      {children}
    </span>
  );
}

/** A figure or a word in a tone, with no shape: "None" in a price column. */
export function Toned({ tone, children }: { tone: "ok" | "warn" | "danger" | "muted"; children: React.ReactNode }) {
  return <span className={s[`text-${tone}`]}>{children}</span>;
}
