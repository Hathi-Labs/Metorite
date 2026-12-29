// When a tap keeps the words of the one tooltip (`ui/Tip.tsx`).

/** What a tap acts on. `data-opens` marks a table row that opens something.
 * There the words go away, because the act is the point. */
export const ACTS = "a, button, input, select, textarea, summary, label, [data-opens]";

/** True when a click leaves the words on the screen: a finger tapped a thing that
 *  does nothing else. A finger cannot point, so the tap is its only way to read them. */
export const tapKeeps = (pointer: string, at: { closest(selector: string): unknown } | null): boolean =>
  pointer === "touch" && at !== null && at.closest(ACTS) === null;
