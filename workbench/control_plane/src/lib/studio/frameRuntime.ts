/**
 * The frame runtime of a custom screen (L4a, task 4784, `ai_studio.md` §5.4).
 *
 * A custom screen runs in the one sandboxed frame of `SandboxedHtml`
 * (`lib/theme/sandbox-frame.ts`: `FRAME_CSP`, `allow-scripts` only). This module
 * holds what goes INTO that frame for a screen, and nothing that runs on a server:
 *
 *  - the token aliases. In the frame each colour token of the app is an alias of a
 *    `--cc-*` value, so a kit block that writes `bg-card` paints `--cc-card`.
 *    `lib/theme/app-tokens.ts` stays the only file that writes `--cc-*`;
 *  - the mount markup: the kit stylesheet, then the bundle, mounted on `load`,
 *    as `SandboxedReact` does it;
 *  - the shims and refusals of the kit build (L4 pin 4).
 *
 * The frame runs React 19.2.4, the React of the app (L4 pin 1). Chat artifacts
 * keep `preact/compat` in `lib/compileArtifact.ts`, and this module changes
 * nothing there. `frameBuild.ts` holds the node build that uses these parts.
 * Fence: `frameRuntime.test.ts`.
 */

/** The bare specifier of the kit entry for a custom screen. */
export const KIT_BLOCKS_SPECIFIER = "@cc/ui/blocks";

/** The entry file, relative to `workbench/control_plane`. It only re-exports. */
export const KIT_BLOCKS_ENTRY = "src/lib/artifactUiBlocks.ts";

/** What the kit build puts in place of `next/link`: a plain `<a>`. */
export const KIT_LINK_SHIM = "src/lib/studio/kitLink.tsx";

/**
 * Text that a file of the kit closure may not hold. The frame has no network
 * (`connect-src 'none'`), and data moves only through the door (L4 pin 5). So a
 * block that fetches, or reads the app cache, cannot work there.
 */
export const KIT_REFUSED_TEXT: readonly { text: string; why: string }[] = [
  { text: "fetch(", why: "the frame has no network. A block reads through the door" },
  { text: "useCachedResource", why: "the frame has no app cache. A block reads through the door" },
];

/** The refused module specifiers. Only `next/link` has a shim. */
export function refusedSpecifier(spec: string): string | null {
  if (spec === "next/link") return null;
  if (spec === "next/navigation") return "the frame has no Next router, so `next/navigation` is refused";
  if (spec === "next" || spec.startsWith("next/")) return `the frame has no Next runtime, so \`${spec}\` is refused`;
  return null;
}

/** Each refused text that `source` holds, with its reason. An empty list passes. */
export function refusedIn(source: string): string[] {
  return KIT_REFUSED_TEXT.filter((r) => source.includes(r.text)).map((r) => `\`${r.text}\`: ${r.why}`);
}

/**
 * Each colour token of the app, and the `--cc-*` value that it aliases in the
 * frame. The keys are the names that `globals.css` maps to `--color-*`. A token
 * with no `--cc-*` partner is not here, and the kit may not use it
 * (`frameRuntime.test.ts` holds that).
 */
export const FRAME_COLOUR_ALIASES: Readonly<Record<string, string>> = Object.freeze({
  "--background": "--cc-bg",
  "--foreground": "--cc-fg",
  "--card": "--cc-card",
  "--card-foreground": "--cc-fg",
  "--popover": "--cc-card",
  "--popover-foreground": "--cc-fg",
  "--primary": "--cc-primary",
  "--primary-foreground": "--cc-primary-fg",
  "--secondary": "--cc-secondary",
  "--secondary-foreground": "--cc-fg",
  // `--cc-muted` is the muted INK (`app-tokens.ts`). The muted fill is the secondary fill.
  "--muted": "--cc-secondary",
  "--muted-foreground": "--cc-muted",
  "--accent": "--cc-accent",
  "--accent-foreground": "--cc-primary-fg",
  "--destructive": "--cc-danger",
  "--destructive-foreground": "--cc-danger-fg",
  "--border": "--cc-border",
  "--input": "--cc-border",
  "--ring": "--cc-primary",
  "--success": "--cc-success",
  "--success-foreground": "--cc-success-fg",
  "--warning": "--cc-warning",
  "--warning-foreground": "--cc-warning-fg",
  // A status hue, never the accent (`statusAccent.ts`).
  "--info": "--cc-info",
  "--info-foreground": "--cc-info-fg",
  "--violet": "--cc-violet",
  "--violet-foreground": "--cc-violet-fg",
});

/** The shape, type and control tokens of the app, aliased the same way. */
export const FRAME_SHAPE_ALIASES: Readonly<Record<string, string>> = Object.freeze({
  "--radius": "--cc-radius",
  "--border-width": "--cc-border-width",
  "--button-radius": "--cc-button-radius",
  "--control-filled-border": "--cc-control-filled-border",
  "--control-state-layer": "--cc-control-state-layer",
  "--control-focus-ring": "--cc-control-focus-ring",
  "--control-label-tracking": "--cc-control-label-tracking",
  "--control-label-transform": "--cc-control-label-transform",
  "--font-app": "--cc-font",
  "--font-app-mono": "--cc-mono",
  "--font-display": "--cc-font",
  "--heading-weight": "--cc-heading-weight",
  "--heading-tracking": "--cc-heading-tracking",
  "--motion-duration": "--cc-duration",
  "--motion-easing": "--cc-ease",
  "--elevation": "--cc-shadow",
});

/** The `:root` block of the aliases. It reads `--cc-*` and writes no `--cc-*`. */
export function frameAliasCss(): string {
  const all = { ...FRAME_COLOUR_ALIASES, ...FRAME_SHAPE_ALIASES };
  const lines = Object.entries(all).map(([app, cc]) => `  ${app}: var(${cc});`);
  return `:root {\n${lines.join("\n")}\n}\n`;
}

/** A colour written as a value: hex, or a colour function. `color-mix()` reads tokens, so it passes. */
export const COLOUR_LITERAL = /#[0-9a-f]{3,8}\b|\b(?:hsla?|rgba?|oklch|oklab|lab|lch|hwb|color)\(/i;

/**
 * The body of the frame for one screen: the kit stylesheet, the root and the
 * bundle. `buildSrcDoc` puts it in the frame with `FRAME_CSP` and the bridge.
 * The mount waits for `load`, so it runs after the bridge, as in `SandboxedReact`.
 */
export function frameMarkup(js: string, css: string): string {
  const style = css.replace(/<\/(style)/gi, "<\\/$1");
  const script = js.replace(/<\/(script)/gi, "<\\/$1");
  return (
    `<style data-cc-kit="">${style}</style>\n` +
    '<div id="root"></div>\n' +
    `<script>window.addEventListener("load",function(){${script}});</script>`
  );
}
