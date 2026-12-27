// The parts of the customer page that show seat tiers (PLN-5b, task 6842).
// They hold no state, and they fetch nothing. `Actions.tsx` holds both.

import type { SeatRow } from "@/lib/format";
import { isTiered, tierName, type SeatTier, type TierOption } from "@/lib/seatTiers";

/**
 * The seats of each plan, from the Console's own counts. Nothing is added up
 * here. With one plan the page shows no such panel, as before.
 */
export function SeatCounts({ seats, tiers }: { seats: SeatRow[]; tiers: SeatTier[] }) {
  if (seats.length <= 1) return null;
  const named = isTiered(tiers) ? tiers : [];
  return (
    <div className="panel">
      <h2 style={{ marginTop: 0 }}>Seats by plan</h2>
      <div className="tablewrap">
        <table>
          <thead>
            <tr>
              <th>Plan</th>
              <th>Bought</th>
              <th>Seated</th>
              <th>Free</th>
            </tr>
          </thead>
          <tbody>
            {seats.map((s) => (
              <tr key={s.plan_slug}>
                <td>{tierName(s.plan_slug, named)}</td>
                <td>{s.purchased}</td>
                <td>
                  {s.assigned}
                  {s.oversubscribed ? " ⚠" : ""}
                </td>
                <td>{s.available}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** The line under the tier of a member whose change waits. */
export function WaitingLine({ text, blocked }: { text: string; blocked: boolean }) {
  return <div className={blocked ? "seatwait warn-t" : "seatwait muted"}>{text}</div>;
}

/**
 * The step under a row that moves one member to another tier. Each choice says
 * when it applies, so the operator reads it before the write.
 */
export function ChangeTier({
  email,
  present,
  replaces,
  options,
  picked,
  busy,
  onPick,
  onConfirm,
  onCancel,
}: {
  email: string;
  /** The name of the tier that the member holds. */
  present: string;
  /** A change waits already, and a move takes its place. */
  replaces: boolean;
  options: TierOption[];
  /** The slug of the picked tier, or "". */
  picked: string;
  busy: boolean;
  onPick: (tier: string) => void;
  onConfirm: (tier: string) => void;
  onCancel: () => void;
}) {
  const pick = options.find((o) => o.value === picked);
  return (
    <div className="confirmblock">
      <fieldset className="tierpick">
        <legend>
          Move {email} from {present} to another tier.
          {replaces ? " The change that waits is dropped." : ""}
        </legend>
        {options.map((o) => (
          <label key={o.value}>
            <input
              type="radio"
              data-seat-step=""
              name="seat-tier"
              value={o.value}
              checked={o.value === picked}
              onChange={() => onPick(o.value)}
            />
            <span>
              <strong>{o.label}</strong>
              <span className="field-hint">{o.description}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="rowactions">
        <button
          type="button"
          title={pick ? undefined : "Pick a tier first."}
          disabled={busy || !pick}
          onClick={() => pick && onConfirm(pick.value)}
        >
          {pick ? `Move to ${pick.label}` : "Move"}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>
          Keep {present}
        </button>
      </div>
    </div>
  );
}
