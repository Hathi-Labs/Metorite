# Brand assets — the Metorite comet mark

These are the source files for the Metorite logo. The app does not import them
at build time. They are the masters that each surface copies or inlines. The
apex landing page (`site/index.html`) **inlines** the SVG and does not link
these files, because that subtree forbids external asset fetches
(`site/AGENTS.md`).

## One solid colour

**The comet has one solid colour and no gradient** (owner, 2026-10-30). It is
**black** (`#000000`) on a light surface and **white** (`#ffffff`) on a dark
surface. Each surface that follows a colour mode swaps the fill with that mode.
An accent never changes it.

## Files

| File | Use |
|---|---|
| `metorite-logo.svg` | The main vector. Solid black, for **light** surfaces. |
| `metorite-logo-dark.svg` | The same shape in solid white, for **dark** surfaces. |
| `metorite-logo.png` | The transparent raster master (918×933), in black. The "M" and the gaps between the streaks are clear. Use it for socials and exports. |
| `metorite-logo-white.png` | The white twin of the raster master, for a dark surface. `make_icons.py` writes it. |
| `favicon.svg` | A white comet on a rounded dark tile. The site's tab icon is this file as a `data:` URI. The app's tab icon is the clear comet. |
| `make_icons.py` | Makes the app's tab, home-screen and dot icons from `metorite-logo.png`. Run `uv run --with pillow python brand/make_icons.py`. Its docstring lists each output. |

The app's vector tab icon is `workbench/control_plane/src/app/icon.svg`. It is
`metorite-logo.svg` on a square canvas. It is black, and it changes to white
when the browser frame is dark (`prefers-color-scheme`).

In the app, `components/MetoriteMark.tsx` draws the comet. It is white in dark
mode and black under the `.light` root class.

The mark is a **knockout**. The "M" and the gaps between the motion streaks are
holes (`fill-rule="evenodd"`), so they show the surface behind them.

## Rasters cannot follow the colour mode

A PNG or ICO has one colour, so each raster icon gets a fixed ground:

- The tab fallback (`favicon.ico`) and the dot icons are a black comet on a
  clear ground.
- The app's home-screen icons (`apple-icon.png`, `icon-192.png`,
  `icon-512.png`, `icon-maskable-512.png`) are a black comet on a white tile.
- The site's `apple-touch-icon` is a white comet on the dark tile of
  `favicon.svg`.

## Site palette

The site accent is a separate decision from the mark. The mark no longer
carries purple, and the accent keeps these values:

| Token | Light | Dark |
|---|---|---|
| Site `--brand` | `#5b4ae0` | `#8b7cf6` |
| Site `--brand-strong` (hover) | `#4a39c9` | `#a595f9` |

On the landing page, the CSS rule `.logo-mark path` sets the header comet to
black. A `prefers-color-scheme: dark` rule sets it to white. So one inline mark
serves both themes.

## Another brand: the brand layer slots (AROH-3d, task 4568)

A build with `BRAND=aroh` keeps the Metorite files above. It swaps four
things through four slots. Each slot leaves a Metorite build unchanged.
AROH-10b (task 6046) widened the third slot from the accent to the look.
AROH-10h (task 6080) added the fourth slot, the icon pack.

| Slot | Where the brand puts it | What reads it |
|---|---|---|
| Logo and mark | The masters go in this folder, as `aroh-logo.svg` (for light surfaces) and `aroh-logo-dark.svg` (for dark surfaces). | `components/ProductMark.tsx` draws the mark of the build. Every surface that shows our mark goes through it. |
| Tab and home-screen icons | `workbench/control_plane/public/brand/<key>/`, with the Metorite names: `favicon.ico`, `icon.svg`, `apple-icon.png`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png` and the four `favicon-needs` and `favicon-reply` dot icons. | `next.config.ts` adds a `beforeFiles` rewrite from the Metorite path to each brand file that exists at build time. `src/lib/brandIcons.ts` holds the list. |
| Look | The brand block between the `BRAND-LAYER-START` and `BRAND-LAYER-END` markers of each `globals.css` (the control plane and the operator console). It holds the colours, the font, the corners, the shadows, the gradients and the motion of the brand. | `layout.tsx` sets `data-brand` on `<html>` only for a brand that is not Metorite. |
| Icon pack | The table `PHOSPHOR` in `workbench/control_plane/src/lib/icons.tsx`: one Phosphor glyph for each Lucide name that the app uses. | `resolveIcon()` in the same file. `components/Icon.tsx` draws each icon through it, and takes `weight` (`bold`, `fill`, `duotone`). |

Rules for the slots:

- The Aroh look is `project-docs/specs/aroh_look.md`. Ishaan widened the
  brand layer on 2026-12-11. Before that date a brand changed the accent and
  nothing else.
- A brand colour appears only in the brand blocks, and in the `AROH_LOOK`
  mirror of `workbench/control_plane/src/lib/theme/themes.ts`.
  The nine gradient stops of the Aroh mark are the one exception. They appear
  in the files of the mark.
  `workbench/control_plane/src/lib/brandLayer.test.ts` fails on any other copy.
- Every rule of a brand block names `data-brand`. A Metorite page has no such
  attribute, so it matches no rule of the block. The same test fails on a
  rule that does not name it.
- A member's accent still wins over the brand accent. Each gradient of the
  look reads `--primary`, so the accent recolours it too.
- A member's colour mode still wins. An Aroh build starts in light mode for a
  member who chose none.
- A screen that differs for the look reads `arohLook()` in `lib/brand.ts`.
  It reads the brand in no second way. Advisory: no test holds this line.
- The icon pack reads the literal `process.env.NEXT_PUBLIC_BRAND` in
  `lib/icons.tsx`, and not `arohLook()`. The bundler then drops each Phosphor
  glyph from a Metorite build. `lib/iconPack.test.ts` holds the two answers
  equal for `aroh`, `metorite` and an empty value. It also fails on an icon
  name in use with no row in `PHOSPHOR`.
- Write the setting as `BRAND=aroh`, in lower case with no space. `brandKey`
  also reads `Aroh`, and the icon pack does not. With `BRAND=Aroh` the look
  is Aroh and the icons stay Lucide. Advisory: no test holds this line.
- Only `lib/icons.tsx` names an icon library (rule 2 of
  `lib/theme/conformance.test.ts`). A sandboxed frame draws Lucide in each
  brand (`lib/iconPackFrames.test.ts`).
- Only `lib/brand.ts` names the `data-brand` attribute in code. No component
  reads the `AROH_LOOK` mirror. The same test fails on both.
- The classes of the look (`aroh-banner`, `aroh-card` and the others) sit in
  the `components` cascade layer. A Tailwind utility on the same element wins.
- The edge of a control reads `--input`, which is the control edge of the
  look. It has a contrast of 3 : 1 or more on its ground. A card edge reads
  `--border`. In the operator console, a field reads `--aroh-control-edge`.
  The same test holds each of them.
- The icon tile is neutral, and it is never a tint of the accent. The glyph
  reads `--aroh-tile-ink`. The active row reads `--aroh-active-ink` and
  `--aroh-active-weight`.
- Under forced colours, the focus ring, the active bar and each selected
  state use `Highlight` and `HighlightText`. That block has no layer, and it
  names a state, never a class.
- The operator console hosts Geist itself, as a static file
  (`workbench/operator_console/public/fonts/`). Its layout loads no font, and
  no font file sits under `src`. So a Metorite console page has the markup of
  before.
- A missing brand icon file is not an error. The Metorite file serves in its
  place.
- A change to the icon files or to `BRAND` needs a new `next build`.

## The Aroh files (AROH-3e, task 4689; rebuilt by AROH-9, task 5940)

The source is the 2026-12 brand guide (Dewin, Figma 2026-12-09). The repo
`Dewin-Solutions/aroh-web` cuts the mark from it with `tools/mark/extract_mark.py`
(`brand/figure/aroh-mark*.svg`), and its `brand/palette/tokens.json` holds the
colours.

| File | Use |
|---|---|
| `aroh-logo.svg` | The mark (rising bars in a circle) in the Forest, Growth and Sky gradient, for **light** surfaces. The mark is never black or near-black (Ishaan, 2026-12-02). |
| `aroh-logo-dark.svg` | The same path in white, for **dark** surfaces. |
| `aroh-lockup.svg` | The mark with the word "aroh" (gradient), for **light** surfaces. The open sidebar shows it. |
| `aroh-lockup-dark.svg` | The same lockup in solid white, for **dark** surfaces. |
| `aroh-logo.png` | The raster master (1056×1040), rendered from `aroh-logo.svg`. `make_icons.py aroh` reads its alpha. |

- In the app, `components/ArohMark.tsx` draws the mark. `ProductMark`
  picks it under `BRAND=aroh`. The mark is nearly square, so its viewBox pads it
  to a square.
- `uv run --with pillow python brand/make_icons.py aroh` writes the ten icon
  files into `workbench/control_plane/public/brand/aroh/`. Each raster icon is
  a white mark on a Deep Forest (`#087A50`) tile, so it reads on a light and
  a dark tab strip. The three SVG icons follow the colour mode.
- The colours of the brand blocks belong to AROH-10b (task 6046). The logo
  slice (AROH-10c, task 6047) changes no colour token.
- The operator console draws the mark in its text colour in place of the
  letter tile (`operator_console/src/app/ProductMark.tsx`).
