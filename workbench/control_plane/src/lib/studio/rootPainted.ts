/**
 * STU-CF-R3. True when the root of a screen frame holds an element and some text: the screen painted, and the frame
 * is no blank page. The runtime calls it one frame after its first commit. It has no import, so the page can test it.
 */
export function rootPainted(el: Pick<HTMLElement, "childElementCount" | "textContent">): boolean {
  return el.childElementCount > 0 && (el.textContent ?? "").trim().length > 0;
}
