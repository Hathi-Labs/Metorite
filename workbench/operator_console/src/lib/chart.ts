// The geometry of the one bar chart (`app/ui/BarChart.tsx`).

/** The top of the axis: 1, 2, 2.5 or 5 times a power of ten, at or over `max`. */
export function axisTop(max: number): number {
  if (!Number.isFinite(max) || max <= 0) return 0;
  const p = 10 ** Math.floor(Math.log10(max));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= max * (1 - 1e-9)) return m * p;
  return 10 * p;
}

/** Which bars carry a label: about `want`, at an even step, from the first. */
export function labelStep(count: number, want = 5): number {
  return Math.max(1, Math.ceil(count / want));
}

/** The height of a bar in percent. A value over zero is never invisible. */
export function barHeight(value: number, top: number): number {
  if (top <= 0 || !Number.isFinite(value) || value <= 0) return 0;
  return Math.max(1, Math.min(100, (value / top) * 100));
}
