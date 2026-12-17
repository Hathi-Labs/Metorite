/**
 * `lib/icons.tsx` in the runtime build of a custom screen (L1a D3, task 4785).
 *
 * `lib/icons.tsx` imports all of `lucide-react`, which is most of the 1.3 MB kit
 * bundle (L4a, "Facts for L1"). The frame does not need that copy: the bridge of
 * the frame already carries the SVG of each icon that the screen names, built by
 * the parent with `buildIconMap` (`lib/iconSvg.ts`) and read with `ccIcon(name)`.
 * So the runtime build (`frameBuild.ts`, `KIT_ICON_SHIM`) resolves `@/lib/icons`
 * to this file, and `components/Icon.tsx` draws the same glyph from that map.
 *
 * The outer `<svg>` carries the defaults of `lucide-react`, so the size, the
 * stroke and the class contract match the app. The shapes come from the map. They
 * are parsed as SVG and copied in as nodes, so this file writes no raw HTML
 * (`htmlSinks.test.ts`). The app never imports this file.
 * Fence: `frameRuntime.test.ts`.
 */
import { createElement, type ComponentType, type CSSProperties, type MouseEventHandler } from "react";

interface ShimProps {
  size?: number;
  className?: string;
  strokeWidth?: number;
  fill?: string;
  color?: string;
  style?: CSSProperties;
  onClick?: MouseEventHandler<SVGSVGElement>;
  [aria: `aria-${string}`]: unknown;
  role?: string;
}

type IconWindow = { ccIcon?: (name: string) => string };

/** "message-circle" | "message_circle" | "messageCircle" → "MessageCircle", as `lib/icons.tsx`. */
function toPascal(name: string): string {
  return name
    .trim()
    .replace(/[-_\s]+(.)?/g, (_, c: string | undefined) => (c ? c.toUpperCase() : ""))
    .replace(/^(.)/, (c) => c.toUpperCase());
}

function kebab(name: string): string {
  return name.replace(/([a-z0-9])([A-Z])/g, "$1-$2").toLowerCase();
}

/** The SVG text of one icon from the bridge of the frame, or "". */
function svgText(name: string): string {
  if (typeof window === "undefined") return "";
  const read = (window as unknown as IconWindow).ccIcon;
  return typeof read === "function" ? read(name) || read(toPascal(name)) || "" : "";
}

/** Copy the shapes of the icon into `el`. Parsed as SVG, so no text becomes markup. */
function fillShapes(el: SVGSVGElement | null, name: string): void {
  if (!el) return;
  const text = svgText(name);
  if (!text) {
    el.replaceChildren();
    return;
  }
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  const root = doc.documentElement;
  if (root.nodeName.toLowerCase() !== "svg" || doc.getElementsByTagName("parsererror").length) return;
  el.replaceChildren(...Array.from(root.childNodes, (n) => document.importNode(n, true)));
}

/**
 * `components/Icon.tsx` reads this from `lib/icons.tsx` (AROH-10h, task 6080).
 * A frame draws Lucide in each brand, so the shim has no weights.
 */
export const iconWeights = false;

const glyphs = new Map<string, ComponentType<ShimProps>>();

/** The component of one icon name. One component for each name, so a re-render keeps it. */
export function resolveIcon(name: string): ComponentType<ShimProps> {
  const key = typeof name === "string" && name ? name : "Zap";
  const known = glyphs.get(key);
  if (known) return known;
  function Glyph({ size = 24, className, strokeWidth, fill, color, style, onClick, ...aria }: ShimProps) {
    return createElement("svg", {
      xmlns: "http://www.w3.org/2000/svg",
      width: size,
      height: size,
      viewBox: "0 0 24 24",
      fill: fill ?? "none",
      stroke: color ?? "currentColor",
      strokeWidth: strokeWidth ?? 2,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      className: ["lucide", `lucide-${kebab(toPascal(key))}`, className].filter(Boolean).join(" "),
      style,
      onClick,
      "data-cc-glyph": key,
      ref: (el: SVGSVGElement | null) => fillShapes(el, key),
      ...aria,
    });
  }
  Glyph.displayName = `KitIcon(${key})`;
  glyphs.set(key, Glyph);
  return Glyph;
}

/** Whether the bridge of the frame holds this icon. */
export function isKnownIcon(name: string): boolean {
  return svgText(name) !== "";
}
