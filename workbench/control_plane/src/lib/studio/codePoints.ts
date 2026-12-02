/**
 * The one count of text length for the Studio editors (STU-AF7f, task 4865).
 *
 * A2 (`studio_manifest.py`) counts a title, a header and a label in code points, so an emoji is one
 * character. The HTML `maxLength` counts UTF-16 units, so an emoji is two. The sections editor and
 * the header editor both use this file, so the field and the model count the same way.
 */

/** The length of a text in code points, as A2 counts it. */
export function codePointLength(text: string): number {
  return [...text].length;
}

/**
 * The `maxLength` of a field whose model takes at most `cap` code points. A code point holds at most
 * two UTF-16 units, so the field is never stricter than the model. The model refuses a longer text
 * with its own sentence.
 */
export function fieldMaxLength(cap: number): number {
  return cap * 2;
}

/** The first `cap` code points of a text. A text within the cap comes back as it is. */
export function clipCodePoints(text: string, cap: number): string {
  const points = [...text];
  if (points.length <= cap) return text;
  // A cut must not leave a joiner or a variation selector with nothing to join.
  return points.slice(0, cap).join("").replace(/[\u200d\ufe0f]+$/u, "");
}

/**
 * The text that a field keeps after a key (STU-AF7f). During an IME composition the text is kept
 * as it is, and `compositionend` clips it. Within the cap it is kept. A key that adds one character
 * (two UTF-16 units at most) to a field that is full is refused: the old text stays and the caret
 * does not move. A paste that goes over the cap is clipped at the cap.
 */
export function typedText(prev: string, raw: string, cap: number, composing: boolean): string {
  if (composing || codePointLength(raw) <= cap) return raw;
  if (codePointLength(prev) >= cap && raw.length - prev.length <= 2) return prev;
  return clipCodePoints(raw, cap);
}
