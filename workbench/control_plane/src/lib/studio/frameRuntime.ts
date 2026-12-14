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
 * L1a (task 4785) adds the icon shim and the JSON form of the mount (S1): the
 * code of a screen crosses as JSON text and runs through `new Function`, so no
 * member text can move the HTML parser out of the script element.
 *
 * The frame runs React 19.2.4, the React of the app (L4 pin 1). Chat artifacts
 * keep `preact/compat` in `lib/compileArtifact.ts`, and this module changes
 * nothing there. `frameBuild.ts` holds the node build that uses these parts.
 * Fence: `frameRuntime.test.ts`.
 */

import { iconsUsedIn } from "../iconRefs";
import { safeScriptJson } from "../theme/sandbox-frame";

/** The bare specifier of the kit entry for a custom screen. */
export const KIT_BLOCKS_SPECIFIER = "@cc/ui/blocks";

/** The entry file, relative to `workbench/control_plane`. It only re-exports. */
export const KIT_BLOCKS_ENTRY = "src/lib/artifactUiBlocks.ts";

/** What the kit build puts in place of `next/link`: a plain `<a>`. */
export const KIT_LINK_SHIM = "src/lib/studio/kitLink.tsx";

/**
 * What the runtime build of a screen puts in place of `lib/icons.tsx` (L1a D3).
 * `lib/icons.tsx` imports all of `lucide-react`, about 1 MB of the 1.3 MB kit
 * bundle. The shim draws the SVG that the bridge already carries (`ccIcon`).
 */
export const KIT_ICON_SHIM = "src/lib/studio/kitIcon.tsx";

/**
 * The Markdown of the Detail block (task 4884). The app resolves this module to
 * `MarkdownBody`, which reaches the router and the chat. The kit build resolves
 * it to `KIT_MARKDOWN_SHIM`, a renderer that is safe in the frame.
 */
export const KIT_MARKDOWN_MODULE = "@/components/studio/detailMarkdown";
export const KIT_MARKDOWN_SHIM = "src/lib/studio/kitMarkdown.tsx";

/**
 * The record picker of the Form block (task 5070). The app resolves this module to the picker of
 * `relationPick.ts`, which reaches the network. The kit build resolves it to `KIT_PICKER_SHIM`,
 * which picks nothing, so a relation is read-only in the frame.
 */
export const KIT_PICKER_MODULE = "@/components/studio/formPicker";
export const KIT_PICKER_SHIM = "src/lib/studio/kitFormPicker.ts";

/**
 * May the Table and the Board write (STU-L4c-2, task 5076)? The app resolves this module to
 * `true`. The kit build resolves it to `KIT_WRITES_SHIM`, which is `false`, so both blocks only
 * show rows in the frame.
 */
export const KIT_WRITES_MODULE = "@/components/studio/gridWrites";
export const KIT_WRITES_SHIM = "src/lib/studio/kitGridWrites.ts";

/**
 * The icon names that the kit blocks draw by themselves: the spinner of `Button`,
 * the arrows of `StudioStat`, the states of `StudioBlockState`, the arrow of the
 * `Select` in `Input.tsx`, the glyphs of a toast, the marks of a `StudioDetail`
 * (its links, task lists, images, and its tag and agent pills), the marks of a
 * `StudioForm` (the arrow of its `SelectButton`, "Add line" and the picker box) and the grid of a
 * `StudioTable` (its title mark and its "more columns" arrow). The last five names are in files of
 * the Table and the Board (the edit mark, the move button, the confirm dialog and the parent
 * crumb). The frame draws none of them, because both blocks only show rows there. The parent adds
 * these names to the icon map of each screen. `frameRuntime.test.ts` holds the list
 * equal to the names in the kit closure, plus the names that a table or a function picks.
 */
export const KIT_ICON_NAMES: readonly string[] = Object.freeze([
  "Loader2", "ArrowUp", "ArrowDown", "CircleCheck", "CalendarX", "Inbox", "SearchX", "Lock", "TriangleAlert",
  "ChevronDown", "CheckCircle2", "AlertCircle", "X",
  "ExternalLink", "SquareCheck", "Square", "ImageOff", "Tag", "Bot",
  "Plus", "Search", "ChevronsUpDown",
  // The studio kit (STU-CF-R1): the pager of `DataTable` and the box of `FileDrop`.
  "ChevronLeft", "ChevronRight", "Upload",
  // The parent caps the icon map of a screen, so the names that the frame draws come first.
  "Table2", "ArrowRight",
  "Pencil", "ArrowRightLeft", "Play", "Info", "CornerDownRight",
  // The app patterns of the kit (STU-CF-R1 KIT2): the view tabs, the sort menu, the steps and the feed.
  "ArrowUpDown", "Calendar", "Check", "Circle", "Columns3",
  // STU-FILE Q10 (task 5776): the file parts of the kit, `FileField` and `FileView`.
  "Paperclip", "FileText", "Image", "Download",
]);

const ICON_PROP_RE = /\bicon\s*[:=]\s*\{?\s*["']([A-Z][A-Za-z0-9]*)["']/g;

/**
 * STU-MAPS MAPS-1a D3. The icons that the map part (`components/ui/MapView.tsx`) draws by itself: the zoom buttons,
 * the close of the card, Try again, and the button of the credit on a narrow map. The parent adds them to the icon map
 * of a screen that imports `@cc/ui/maps` only. `frameRuntime.test.ts` holds the list equal to the names in MapView.
 */
export const MAP_KIT_ICON_NAMES: readonly string[] = Object.freeze(["Plus", "Minus", "X", "RotateCw", "ChevronRight", "Info"]);

/**
 * The icon names of a screen, for the icon map of the bridge (L1a D3): each
 * literal `<Icon name="X">`, `icon="X"` and `icon: "X"` of the source, then the
 * names that the kit blocks draw by themselves. A name computed at run time is
 * not seen. `files` maps each path of the screen to its source.
 */
export function screenIconNames(files: Readonly<Record<string, string>>, codeFirst = true, maps = false): string[] {
  const out = new Set<string>();
  for (const src of Object.values(files)) {
    for (const n of iconsUsedIn(src)) out.add(n);
    for (const m of src.matchAll(ICON_PROP_RE)) out.add(m[1]);
  }
  // MAPS-1a D3: a screen that imports `@cc/ui/maps` gets the icons of the map part, before the kit names, so the cap
  // of the icon map never drops the zoom buttons.
  if (maps) for (const n of MAP_KIT_ICON_NAMES) out.add(n);
  // STU-LAND (task 5554): off the code-first fact, the frame gets main's icon list, with no icon of the studio kit.
  for (const n of KIT_ICON_NAMES) if (codeFirst || !STUDIO_KIT_ICON_NAMES.has(n)) out.add(n);
  return [...out];
}

/** The icons that the studio kit added to {@link KIT_ICON_NAMES} (STU-CF-R1 and KIT2). Off the code-first fact, none. */
export const STUDIO_KIT_ICON_NAMES: ReadonlySet<string> = new Set([
  "ChevronLeft", "ChevronRight", "Upload", "ArrowUpDown", "Calendar", "Check", "Circle", "Columns3",
  // STU-FILE (task 5776): the file parts.
  "Paperclip", "FileText", "Image", "Download",
]);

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
  // The tip surface of `AnchoredPanel`, which `SelectButton` of the Form brings (task 5070).
  // The `--cc-*` contract has no tooltip pair, so a tip is the inverted page: ink as the fill.
  "--tooltip": "--cc-fg",
  "--tooltip-foreground": "--cc-bg",
  // The category ramp (`categorical.ts`), which a tag pill of the Detail reads.
  // The `--cc-*` contract has no category hue, so in the frame each slot reads
  // the muted ink. The word of the tag stays the signal (task 4884).
  ...Object.fromEntries(Array.from({ length: 12 }, (_, i) => [`--cat-${i + 1}`, "--cc-muted"])),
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
 * code. `buildSrcDoc` puts it in the frame with `FRAME_CSP` and the bridge. The
 * mount waits for `load`, so it runs after the bridge, as in `SandboxedReact`.
 *
 * `js` is one script, or a list that runs in order (the runtime, then the bundle
 * of the screen). Each script crosses as JSON text (`safeScriptJson` escapes each
 * `<`), and `new Function` runs it. `FRAME_CSP` allows `'unsafe-eval'`. So member
 * text such as `<!--<script>` never reaches the HTML parser, which would then
 * swallow the bridge script after the body (L1a S1). Do not escape `<!--` in the
 * text instead: `\!` is a syntax error in a regex with the `u` flag.
 *
 * The script removes its own element when it runs, before the load. So the DOM
 * that the code of the screen reads holds no script of the frame (L1a fix round,
 * P1-1). The screen SDK does the same, and it holds the nonce.
 */
export function frameMarkup(js: string | readonly string[], css: string): string {
  const style = css.replace(/<\/(style)/gi, "<\\/$1");
  const scripts = typeof js === "string" ? [js] : [...js];
  return (
    `<style data-cc-kit="">${style}</style>\n` +
    '<div id="root"></div>\n' +
    "<script>(function(){" +
    "var me=document.currentScript;if(me&&me.parentNode)me.parentNode.removeChild(me);me=null;" +
    `var s=${safeScriptJson(scripts)};` +
    "window.addEventListener(\"load\",function(){" +
    "for(var i=0;i!==s.length;i++){(new Function(s[i]))();}" +
    "});})();</script>"
  );
}
