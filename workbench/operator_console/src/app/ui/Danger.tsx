// The acts that take something away. They sit at the bottom of the thing that
// a person opened, and closed (task 7049). No row and no page head holds one.
//
// It draws a list and no dialog: each act opens the confirm step of its owner.

import { Button } from "./Button";
import s from "./ui.module.css";

export type DangerRow = {
  /** The accessible name of the button: the act, and in a list its target. */
  name: string;
  /** The word on the button and at the start of the row. */
  label: string;
  /** What happens, and if a person can undo it. */
  line: string;
  run: () => void;
};

export function Danger({ rows }: { rows: DangerRow[] }) {
  // A role that may do none of them sees no empty box.
  if (rows.length === 0) return null;
  return (
    <details className={s.danger}>
      <summary>Danger zone</summary>
      <ul>
        {rows.map((r) => (
          <li key={r.label}>
            <div>
              <strong>{r.label}</strong>
              <span>{r.line}</span>
            </div>
            <Button name={r.name} onClick={r.run}>
              {r.label}
            </Button>
          </li>
        ))}
      </ul>
    </details>
  );
}
