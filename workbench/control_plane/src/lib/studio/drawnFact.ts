/**
 * Task 6001. Is something drawn in the root of a screen frame? The bar of the Studio IDE reads it to decide whether to say
 * "The screen is empty". A canvas, an image, an svg, a video, an input or a coloured box of a real size counts, so a
 * viewer, a chart or a map that draws late is no empty screen.
 *
 * ⚠️ This is NOT the rule of the automatic check. The check keeps `rootPainted` and `viewBlank` (`viewWalk.ts`), which
 * fail an empty view on purpose (task 5761). This looser fact only moves the state of the editor's bar. It has no import.
 */
const MIN_PX = 80;

export function somethingDrawn(root: HTMLElement | null): boolean {
  if (!root) return false;
  const big = (el: Element) => {
    const r = el.getBoundingClientRect();
    return r.width >= MIN_PX && r.height >= MIN_PX;
  };
  if ((root.textContent ?? "").trim().length > 0 && root.childElementCount > 0) return true;
  const parts = Array.from(root.querySelectorAll("input, textarea, select, canvas, img, svg, video"));
  if (parts.some((el) => /^(input|textarea|select)$/i.test(el.tagName) || big(el))) return true;
  return Array.from(root.querySelectorAll<HTMLElement>("div, section, span, main")).some((el) => {
    if (!big(el)) return false;
    const bg = getComputedStyle(el).backgroundColor;
    return bg !== "" && bg !== "transparent" && !/^rgba\(.*,\s*0\)$/.test(bg);
  });
}
