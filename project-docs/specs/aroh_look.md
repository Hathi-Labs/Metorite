# The Aroh look — the design bible for the Aroh app

**Status: ACTIVE, 2026-12-11. Decision 25 (lines) added 2026-12-29.** Ishaan set it in chat on 2026-12-11, and he
answered 16 design questions the same day (§2). Board: **AROH-10**, Metorite
task **6045**, under AROH-9 (task 5938).
Since 2026-12-29 (task 7137), the My Day layout can draw on Metorite too,
behind `NEXT_PUBLIC_MY_DAY_REFRESH` (default off, §8.2.1).

**Every lane that designs or restyles an Aroh screen reads this file first.**
A screen that breaks a rule here is a defect. The reference pictures are the
source when this text says nothing:

| Picture | Mode |
|---|---|
| `mockups/aroh_look/home-dark.jpg` | Dark: atmospheric, a little technical |
| `mockups/aroh_look/home-light.jpg` | Light: clean, editorial, professional |

Ishaan's brief, in his words, is Appendix A. Light mode is clean, editorial
and professional. Dark mode is atmospheric and a little more technical. Both
must feel like **Aroh**.

⚠️ **The pictures show the word "Devin" in the corner. That word is NOT our
brand.** The brand is **aroh**. The logo is the new aroh.si mark (§5). Never
copy the word from the pictures.

---

## 1. Scope and the seams

- **Aroh builds first.** Everything here renders only in a build with
  `BRAND=aroh` (`data-brand="aroh"` on `<html>`). A Metorite build stays as it
  is: the glass look of `glass_look.md` (D143, D149). After Aroh goes live,
  Ishaan offers the look to Vijay for Metorite. Vijay decides that.
- **This widens the brand layer of AROH-3d.** Before this spec, a brand
  changed only the accent, the logo and the tab icons (`brand/README.md`). Now an
  Aroh build may also change the surface tokens, the gradients, the font and
  the layout of the first-wave screens (§8). Ishaan set the AROH-3d rule, and
  Ishaan widened it on 2026-12-11.
- **Keep the seams.** The colours live only in the brand blocks of
  `globals.css` (between the `BRAND-LAYER` markers) and in the `themes.ts`
  mirror. A layout difference reads the brand from one helper, never from a
  second check. Icons come from the app's icon seam. Navigation stays one
  shell (`navigation_shell.md`).
- **`arohLook()` changes only the skin** (AROH-11, task 6217, Ishaan
  2026-12-12). An Aroh build runs the same screens, features and flows as
  Metorite. The helper may pick a token, the colour mode, the lockup, an icon,
  a photograph or a pill button. It never switches a screen, a panel, a
  feature or a flow. Fence: `src/lib/arohLookFence.test.ts` (task 6268). It
  counts each use against an allow-list, so a new use fails CI. A new row needs
  the section of this spec that allows it and Ishaan's Approve on the task.
- **Both modes share one layout.** Dark and light use the same layout,
  component sizes, type and spacing. Only the colour tokens, the shadows and
  the surface treatment change. A mode switch must never feel like a switch
  of application.

## 2. Ishaan's decisions (2026-12-11)

| # | Question | Decision |
|---|---|---|
| 1 | Who gets the look | Aroh builds first. Metorite later, if Vijay agrees |
| 2 | Font | **Geist Sans** |
| 3 | What Home is for | **Work first, apps below** |
| 4 | Where Admin lives | **A Settings area**, out of the sidebar and out of Home. Withdrawn: Admin is the Metorite group of the sidebar (AROH-11b), and Settings are the Metorite pages (AROH-11c) |
| 5 | Sidebar | **Groups, fewer rows.** My Profile and Sign Out go into the menu under the name |
| 6 | The welcome banner | **Full banner, like the mockup** |
| 7 | First colour mode | **Light first** (a member may switch) |
| 8 | Approvals | **On Home and in the bell.** The full list is the Metorite Approvals page (AROH-11c) |
| 9 | Gradients | **Strong in the banner and onboarding, soft on cards, none on inner pages** |
| 10 | Icon colour | ~~All icons emerald~~. **Replaced 2026-12-28** (task 7015): each icon takes the colour that Metorite gives it in the same place. See decision 24 |
| 11 | Onboarding | **The same as aroh.si:** its photographs, glass cards and pill buttons. **Replaced 2026-12-12** (task 6217, AROH-11d): the Metorite flow and frame, with the Aroh photographs, lockup, tokens and pill buttons as skin (§8.3) |
| 12 | Logo | **Lockup: the mark + "aroh"** in the open sidebar. The mark alone in the folded rail and the tab |
| 13 | First wave | **Shell, Home, onboarding, Settings area.** The Settings area is withdrawn (AROH-11c) |
| 14 | Review | **Captures on the task, and the Aroh test stack** |
| 15 | Motion | **Calm** |
| 16 | Phone | **A full mobile layout** |
| 17 | Icon pack (2026-12-11, after the preview) | ~~Phosphor, Fill everywhere~~ (Ishaan, 2026-12-11). **Replaced 2026-12-28** (task 7015): the Lucide icons of Metorite. See decision 24 |
| 18 | Light-mode reading (2026-12-11, after the preview) | **Grey secondary text, faint card and field edges, and pale green icons and tiles were too weak.** §3.1 now holds stronger values |
| 19 | Logo in the preview | The preview must hold 10c. The first preview left it out |
| 20 | Icon tiles in light mode (accessibility review, 2026-12-11) | **A neutral tile, never a green tint.** `#087A50` on `#F0F4F1` (4.8:1). It replaces the `#DCECE6` tile of decision 18. **Replaced 2026-12-28** (task 7015): the tile stays neutral, and its glyph is the secondary text colour. The `#087A50` glyph is withdrawn |
| 21 | Status not by colour alone | The active sidebar row also goes from weight 500 to 600. Online shows the word, not only the dot (withdrawn with the member row, AROH-11b). Under `forced-colors: active`, the active bar and every focus ring use the `Highlight` system colour |
| 22 | The search shortcut | ⌘K on macOS and iPadOS, Ctrl+K on Windows and Linux, from the platform. No badge on a touch-only phone. The `$$ + K` in the light mockup is a fault of the picture. Withdrawn with the Aroh header: the shell bar is Metorite's (AROH-11c) |
| 23 | Landmarks and keyboard | Home's Needs you and Your apps are each a `<section aria-labelledby>`. The skip link and the roving sidebar list are withdrawn: the shell is Metorite's (AROH-11b) |
| 24 | Icons (2026-12-28, task 7015) | **The same icons as Metorite:** the Lucide outline glyphs, in the sizes, the strokes and the colour rules of Metorite. Ishaan, 28 Dec 2026: "can we use the same icon packs Metorite uses on Aroh? I see the Aroh icon packs are bold and coloured, and they are not really looking good. Metorite is looking nice." It replaces decisions 10 and 17, and the glyph colour of decision 20 |
| 25 | Lines (2026-12-29, task 7095) | **No line round a card, a panel or a list.** Ishaan, 29 Dec 2026: "can we better this ui, these thin lines", then "okay lets go ahead with option b". The sidebar, the title bar, the rails and the page are one ground. Only the cards and the chat stand out, by a white surface and a soft shadow. It replaces the card line of decision 18. The page is a step darker, so a card is easy to see. A control keeps its edge. Step 2 of the task puts the content of a page with no card on one. **Aroh only.** Vijay, 29 Dec 2026: "No, keep Metorite as it is". Each edge rule names the brand inside `:where`, and `brandLayer.test.ts` holds it. |

## 3. Colour

### 3.1 The tokens

| Role | Dark | Light |
|---|---|---|
| Background (the page behind everything) | `#080E0C` | `#F0F4F1` warm off-white, never pure white (was `#F7F9F7`, decision 25) |
| Sidebar | `#080E0C` (the background) | `#F0F4F1` (the background, decision 25) |
| Surface (cards) | `#16231D` (was `#111B17`, decision 25) | `#FFFFFF` |
| Elevated (a raised card, a menu, a hover) | `#1B2A22` | `#FFFFFF` plus a soft shadow |
| Primary text | `#F1F5F2` | `#17211C` |
| Secondary text | `#A3B3AA` | `#47544D` (was `#59665F`, decision 18) |
| Divider (inside a surface only, decision 25) | `#27352E` | `#DFE6E1` |
| Control edge (input, select, checkbox, toggle) | `#647A6F` (3.5 on `#16231D`, 3.3 on `#1B2A22`) | `#7E8C83` (3.5 on white, 3.2 on `#F0F4F1`), for WCAG 1.4.11 |
| Active row text and icon | `#35D68A` | `#065C3C`, weight 600 (decision 21) |
| Primary (active state, main button) | `#35D68A` emerald | `#087A50` deep forest |
| Text on primary | `#080E0C` | `#FFFFFF` |
| Fresh accent (sparingly: a dot, a ring, a gradient stop) | `#35D68A` | `#20B879` |

`#A3B3AA` is our choice. The brief gave no dark secondary text colour.

### 3.2 Contrast (measured 2026-12-11, WCAG 2)

| Pair | Ratio |
|---|---|
| `#F1F5F2` on `#080E0C` / `#16231D` / `#1B2A22` | 17.7 / 14.8 / 13.6 |
| `#A3B3AA` on `#16231D` / `#1B2A22` | 7.4 / 6.8 |
| `#35D68A` on `#16231D` | 8.6 |
| `#080E0C` on `#35D68A` (dark button) | 10.3 |
| `#17211C` on `#F0F4F1` | 14.9 |
| `#47544D` on `#FFFFFF` / `#F0F4F1` | 7.9 / 7.2 |
| `#7E8C83` (control edge) on `#FFFFFF` / `#F0F4F1` | 3.5 / 3.2 |
| `#065C3C` on `#FFFFFF` (active row) | 8.1 |
| `#087A50` on `#FFFFFF` / `#F0F4F1` | 5.4 / 4.8 |
| `#FFFFFF` on `#087A50` (light button) | 5.4 |

Three rules follow from the numbers:

1. **Do not put white text on `#35D68A`.** It measures 1.9. Use `#080E0C`.
2. **Do not use `#20B879` for text.** It measures 2.6 on white. It is a fill
   and a decoration only.
3. **Never use a low-contrast grey for essential information.** Secondary
   text is the secondary token above, and nothing lighter. A border colour is
   never a text colour.

### 3.3 Where emerald goes

Emerald marks the **active state and the important action**, and nothing
else: the active sidebar row, the main button, a focus ring, a live dot, the
small rule under the banner text and the bar before a section title.

**An icon is not emerald because it is an icon** (decision 24). It takes the
colour that Metorite gives it in the same place. A navigation icon and a tile
icon are muted. A feed row and a feed tab show the hue of their app. An icon is
emerald on the open sidebar row, and where Metorite uses its own accent, such as
a link, an open view tab and the main button.

**No green outlines.** A card has a thin neutral border, never a green one
and never a glow. Use dark neutral surfaces with restrained emerald.

## 4. Type

- **Geist Sans** for all app text, through `next/font` (OFL licence). Geist
  Mono for code. aroh.si keeps its own font. The app does not take it.
- The welcome heading: **30 to 36 px**. In the full banner the name line may
  go larger (the mockups show the name at about 56 px, weight 700).
- Card titles: **15 to 16 px**, weight 600.
- Descriptions: **13 to 14 px**, in the secondary text colour.
- Section titles: 18 to 20 px, weight 600, with a 3 px emerald bar before them.
- Section caps in the sidebar: 11 px, uppercase, wide letter spacing.
- The 12 px floor of `glass_look.md` still binds.

## 5. Logo

- **The source is aroh.si**: `Dewin-Solutions/aroh-web`,
  `brand/figure/`, from AROH-9a (2026-12-10). `aroh-mark.svg` is the gradient
  mark. `aroh-lockup.svg` is the mark with the word. `aroh-mark-white.svg` and
  `aroh-lockup-white.svg` are the solid white forms.
- These files replace the old figure in `brand/aroh-logo*.svg`.
- The open sidebar shows the lockup. The folded rail, the tab icon and the
  home-screen icons show the mark alone.
- ⚠️ The mark has a fixed gradient id (`aroh-g`). Two inline copies on one
  page collide. `ArohMark.tsx` must make the id unique for each copy
  (`useId`).
- Check the gradient mark on `#080E0C`. If it is weak there, use the white
  mark in dark mode.

## 6. Shape, space, depth and icons

- **Corner radius:** 12 px for a row, a button and a small tile. 16 px for a
  card, the banner and the page.
- **Spacing:** an 8 px system (4 for the tightest gap, then 8, 16, 24, 32,
  48). There is clearly more space between sections than inside them (the
  mockups use about 32 px between sections).
- **Lines (decision 25):** a line has one of three jobs, and each job has its
  own token.
  - `--surface-edge` goes round a card, a panel or a list. It is clear. A
    forced-colours page draws it, so write `transparent` and never `none`.
  - `--border` divides the parts inside one surface. It is faint. `--row-line`
    (the rows of My Day and of the mail list) and `--frame-line` (a title bar,
    a rail) are clear.
  - `--input` is the edge of a field, a checkbox and a tick. It keeps 3:1. A
    small button or link that had a plain line, and a choice that is not
    chosen, has a soft fill and its words, with no edge. The chosen one has the
    accent edge.
  - A card or a box inside a card has a soft fill (`--inner-card`), with no
    line and no shadow.
  - A menu, the Ask bar and a sidebar that peeks float, so each keeps a hair
    of an edge.
- **One ground:** the sidebar, the title bar, the rails and the page have no
  panel. Text on the bare ground is for heads, tabs and filters. The content
  of a page sits on a card: `SectionCard` for a settings section, and the class
  `page-card` for a list or a table.
- **Shadows:** a card stands out by its tone and a soft shadow. Light mode uses
  `0 1px 3px rgb(23 33 28 / .06), 0 12px 30px -12px rgb(23 33 28 / .18)`. Dark
  mode uses a lighter surface step and a faint light on the top edge.
- **No page rule:** a page sets no edge of its own. The tokens and the block
  "The edges of the page" in `globals.css` hold every rule. Fence for the
  tokens and the block: `src/lib/brandLayer.test.ts`. No test reads each page,
  so for a page this rule is advisory.
- **The operator console** keeps its own page, card and line for now. A digest in
  the same test holds them.
- **Icons: Lucide, the same as Metorite** (decision 24). `lib/icons.tsx` is the
  one icon seam, and it reads no brand. Each brand draws the same glyph, stroke
  and size.
  - An icon does not show the active state by its shape (§6a). The icon of the
    open sidebar row takes the ink of its row (decision 21). Metorite draws that
    one icon grey, so it is the one difference that stays.
  - The icon of a My Day tile and of an empty card is the secondary text colour
    on a neutral ground.
  - No rule of the brand layer names an icon. No rule of the design refresh sets
    the size of a sidebar icon.
  - Fence: `src/lib/iconPack.test.ts`.
- **The edge of a control** (input, select, checkbox, toggle) uses the
  control edge token: 3:1 or more against its ground (WCAG 1.4.11). A card
  edge may be lighter, because a card is not a control.

## 6a. Accessibility rules (decisions 20 to 23)

- **No state by colour alone.** The active sidebar row has the fill, the
  3 px bar AND weight 600 (500 when not active). A badge has a number or a
  word. The Online word left with the Aroh member row (AROH-11b).
- **Forced colours.** Under `@media (forced-colors: active)`, the active bar,
  the focus ring and each selected state use `Highlight` and `HighlightText`.
  Nothing that carries meaning is a background image or a box-shadow only.
- **The search shortcut** reads the platform (`navigator.userAgentData`, then
  `navigator.platform`): ⌘K on macOS and iPadOS, Ctrl+K elsewhere. A
  touch-only phone shows no badge.
- **Landmarks.** Home's Needs you and Your apps are each a
  `<section aria-labelledby>` with a real heading.
- **Withdrawn by AROH-11b (task 6220).** An Aroh build draws the Metorite
  shell, so it has no skip link, no labelled sidebar `<nav>` and no
  roving-tabindex sidebar list of its own. A change to the landmarks or the
  keyboard of the shell is a change for both builds.
- **The fence.** An automatic check (axe-core) of each Aroh screen, in light
  and dark, shows no serious or critical finding.

## 7. Gradients and motion

### 7.1 Gradients (decision 9)

| Place | Treatment |
|---|---|
| Home banner | Strong. Flowing emerald waves from the right, fading to the surface on the left, where the text sits. Dark: deep emerald on `#080E0C`. Light: mint to forest on white |
| Onboarding | The aroh.si photographs and glass (§9) |
| Cards on Home | Soft. A faint emerald glow in one corner, and a slight top-to-bottom sheen. The text area stays calm |
| The AI Studio cards | A soft decorative wave or shape on the right half, as in the mockups |
| Sidebar foot | Withdrawn by AROH-11b: the foot is the Metorite account row. The `.aroh-sidebar-hill` rule has no caller |
| Inner pages (tables, forms, lists, settings) | **No gradient.** Flat, for reading |
| The Operator Console | One soft wash of the accent behind the glass menu. `operator_console_redesign.md` §4.4 rule 6 owns it (29 Dec 2026, task 7053. Decided by night-orch for Ishaan, review by Ishaan pending) |

A gradient never sits behind body text at less than the contrast of §3.2.

### 7.2 Motion (decision 15: calm)

- The banner wave drifts slowly (a loop of 20 s or more).
- A card lifts 1 to 2 px on hover, and its border brightens a little.
- Pages fade in, about 150 to 200 ms.
- `prefers-reduced-motion` turns every one of these off.
- Use transform and opacity only. Never animate layout.

## 8. The screens of the first wave

### 8.1 The shell: sidebar and header

**Sidebar** (AROH-11b, task 6220, Ishaan 2026-12-12 on task 6217: "Aroh is
Metorite with a skin"):

- An Aroh build draws the Metorite sidebar, with the same rows, order and
  flags. The rows are My Day, Chat, the starred apps with their badges, and
  the Admin group. Add apps, All apps and the account row follow them.
- Decision 5 is withdrawn: the three Aroh groups, the member row at the head
  and the Settings foot.
- The skin stays: the Aroh lockup, the brand tokens, and the open row. The
  open row has a soft emerald fill, an emerald icon and a 3 px emerald bar
  (`AROH_ACTIVE_ROW` in `Sidebar.tsx`). Its weight is 600
  (`AROH_ACTIVE_WEIGHT`). It is the one brand read of the sidebar.
- Fence: `src/lib/shell/arohShell.test.ts`, "the nav of an Aroh build is the
  Metorite nav".

**Header** (AROH-11c, task 6221, Ishaan 2026-12-12: Aroh is Metorite with a
skin):

- An Aroh build draws the Metorite shell bar (`ShellFrame`), in the frame
  that the same flags give Metorite. With the shell nav flag on, the desktop
  draws no header row. The one field (D102) is then the Ask bar at the foot
  of the page. The Aroh header (`ArohBarRow`) is retired.
- The bell, the mode switch and the dialogs at the end place have no Aroh
  form.

**Assistant panel** (AROH-10j, task 6216, Ishaan 2026-12-12):

- With the chat flag on, an Aroh build has the one assistant of Metorite
  (D99): `AssistantDock` in `AssistantWorkArea`. It is not a second assistant.
  It takes the Aroh tokens, so the accent is emerald.
- Desktop: the panel sits beside the page. The assistant button and ⌘J
  (Ctrl+J) open and close it. ⌘K puts the cursor in the one field (D102), as
  in Metorite.
- Phone: the bottom bar's Ask tab opens the full-height sheet. The Menu
  drawer is the Metorite drawer (AROH-11b), so it has no Aroh door of its own.
- With the flag off, the shell has no assistant, as before.
- Fence: `src/lib/shell/arohShell.test.ts`.

### 8.2 Home (decisions 3, 6, 8)

**Replaced on 2026-12-12 (AROH-11a, task 6219).** Ishaan's rule: Aroh is
Metorite with a skin. An Aroh build draws the Metorite `/` (My Day or Welcome
back, picked by `NEXT_PUBLIC_MY_DAY`) with the Aroh tokens. This slice
removes the Aroh Home below and its code. Fence:
`src/lib/shell/homePage.test.ts`. The list below is history.

Top to bottom:

1. **The full welcome banner.** "Welcome back," on one line, the first name
   large and bold below it, then "Your personal apps, your team's work, and
   the agents doing it." A short emerald rule sits under the text. The
   gradient waves fill the right side.
2. **Needs you.** The work first: waiting approvals, today's tasks and
   meetings, and what the agents did. Approvals show here and in the bell.
3. **The app launcher.** The cards of Personal Center, Apps and AI Studio, as
   in the mockups. Each card has a neutral icon tile (decision 24), a title, a one-line
   description and a round arrow button.

Home holds **no Admin section** (decision 4). The sidebar is for navigation,
and Home is for discovery. A card on Home describes. A sidebar row only names.

#### 8.2.1 The My Day layout on Metorite (task 7137, 2026-12-29)

AROH-8 stage 8b (task 4947) gave My Day a head band, three tiles, one Overdue
group and calm empty states. A second build flag now gives that layout to
Metorite.

- **The flag** is `NEXT_PUBLIC_MY_DAY_REFRESH`. The default is off. The value
  must be exactly 1.
- **It turns on only My Day.** The shell, chat, onboarding and the theme
  default do not change. `MY_DAY_REFRESH` in `designRefresh.ts` holds the rule.
  `NEXT_PUBLIC_DESIGN_REFRESH=1` also turns it on, so Aroh keeps its layout. Only
  the two narrow rules below change Aroh.
- **The colours are the Metorite tokens.** `globals.css` gives the page root
  the palette when `<html>` has no `data-refresh`.
- **The picture.** Light mode draws the Metorite onboarding picture. Dark mode
  draws the plain card, because the pale sky is a white block there.
- **The setup card** of task 7116 draws in this layout on both brands.
- **A narrow feed**, on both brands. The window is 640px or more, and a feed
  group is under 40rem. The acts of a row go under the title and always show.
  The title takes two lines, and the time joins the source line.
- **A narrow head**, on both brands. The head is under 38rem. The three tiles
  stay in one row, in the phone form. The picture is a strip above the text.
- **The page area decides**, not the window. CSS container queries measure it,
  because the dock and the sidebar change it. Fence: `myDayNarrow.test.ts`.
- Fences: `designRefresh.test.ts` and `myDayRefresh.test.tsx`.

### 8.3 Onboarding (decision 11, replaced 2026-12-12)

**Aroh is Metorite with a skin** (Ishaan, task 6217, comments 102a275b and
640cbed9). Onboarding is the Metorite flow in one frame,
`components/onboarding/OnboardingFrame.tsx` (AROH-11d, task 6222). The refresh
flag `NEXT_PUBLIC_DESIGN_REFRESH` alone picks the frame or the classic card,
for both brands. An Aroh build changes only these skin parts:

- **The lockup** of §5 in place of the tile and the name.
- **The photographs** from `aroh-web/brand/backgrounds/`, in the picture
  panel on a wide screen and in the band on a phone. Sign-in shows the sky,
  the welcome shows the meadow, and the set-up shows the green aura. Dark mode
  shows the night field.
- **The colour tokens** of §3, and the member's colour mode. The frame of
  Metorite is always light.
- **The pill buttons** of `aroh-web/brand/components/buttons.css`. The main
  act is the evergreen pill with the round lime "seed" that holds the arrow.
  A view has one main act. The ghost pill is the second act. The pills show
  only inside the frame.

The glass card and the text on a full-bleed photograph are gone. Copy the
values into the brand layer. Do not link the aroh.si files at run time.
Fence: `components/onboarding/arohOnboarding.test.tsx`.

### 8.4 Settings (decision 4, replaced by AROH-11c)

- **Retired (AROH-11c, task 6221, Ishaan 2026-12-12).** An Aroh build draws
  the Metorite Settings pages. `/settings` goes to Appearance. No left list,
  frame or area page wraps the Settings, Integrations or Approvals pages.
- The pages keep the Aroh tokens. An item shows only to a member who may use
  it. Hiding is never a permission (`CLAUDE.md` §2).
- Fence: `src/lib/shell/settingsArea.test.ts`.

### 8.5 Phone (decision 16)

Below tablet width, the cards stack in one column and the banner gets
shorter. The phone has no header row, as in Metorite (AROH-11c). The Menu
drawer is the Metorite drawer, a sheet from the bottom (AROH-11b). It holds
the account header, the search, the bell, the apps and the account foot. The
open row takes the Metorite tint of the accent, so it is emerald.

### 8.6 The box runner on a member's machine (AROH-11g, task 6277)

The box runner command (Integrations, Box) names Aroh on an Aroh member's
machine. Each name that the member sees follows the brand key. These are the
script folder (`~/.local/lib/aroh`), the unit and timer names
(`aroh-machine-health`) and the launchd label (`com.aroh.machine-health`).
They also include the macOS log folder, the Windows script folder, the task
name "Aroh machine health" and the here-document marker.

The repo keeps ONE copy of each served file, with the Metorite name. The Aroh
command downloads it and renames on install with `sed`. On Windows it uses
PowerShell `.Replace`. A Metorite build stays byte-equal. The code is
`machineHealthNames()` in `src/lib/machineHealthNames.ts`. The fence is
`src/app/integrations/lib/box.test.ts`.

**Kept Metorite on both brands**, because `scripts/machine_health_report.py`
reads or writes them:

- `~/.config/metorite/machine-health.env` and `%APPDATA%\Metorite`, the env
  file.
- The state file under `~/.local/state/metorite` and `%LOCALAPPDATA%\Metorite`.
- The env keys `METORITE_MCP_URL` and `METORITE_BOX_TOKEN`, and the
  placeholders `METORITE_HOME` and `METORITE_CURRENT_USER`. The rewrite never
  matches an upper-case name.
- The served file names in the download address. They name the one copy.

## 9. The problems this look fixes

| Area | Problem | Fix |
|---|---|---|
| Sidebar | Too crowded, with repeated descriptions | Compact navigation with clear groups |
| Type | Small, low-contrast text | Strong hierarchy and readable secondary text |
| Cards | Every card looks the same | More depth, soft gradients and differentiated icons: each app has its own Lucide glyph, in the colour that Metorite gives it (decision 24) |
| Green | Too much green outline | Dark neutral surfaces with restrained emerald |
| Spacing | Dense and tiring | More space between sections |
| Navigation | The sidebar and Home repeat everything | The sidebar navigates, and Home is for discovery |
| Admin | It looks like another app group | A separate Settings area, like a utility. Withdrawn (AROH-11c): Admin is the Metorite group |
| Header | It wastes space | Search, notifications and profile controls (the profile menu sits at the top of the sidebar, §8.1) |

## 10. How a lane works on this look

1. Read this file, `DESIGN_SYSTEM.md` and `glass_look.md` §GL-11.
2. Build behind `BRAND=aroh`. A Metorite build must not change by one pixel.
3. Capture **before and after**, in light and dark, at compact density,
   under a changed accent, at phone width, and beside the neighbouring screen.
4. Post the captures on the task and deploy to the Aroh test stack. Ask
   Ishaan "Approve" or "Change it" (decision 14). UI changes need his
   approval (fleet rule, 2026-12-09).
5. A verifier who did not build it checks it against this file.

## 11. Slices

| Slice | What | Depends on | Task |
|---|---|---|---|
| AROH-10a | This spec and the pictures | — | 6045 |
| AROH-10b | Tokens and font: §3, §4, §6 in the brand blocks and `themes.ts`, contrast fences, light first | 10a | 6046 |
| AROH-10c | Logo: the new mark and lockup, `useId`, the icon set | 10a | 6047 |
| AROH-10d | Shell: §8.1 | 10b, 10c | 6048 |
| AROH-10e | Home: §8.2 | 10b | 6049 |
| AROH-10f | Onboarding: §8.3 | 10b, 10c | 6050 |
| AROH-10g | Settings area: §8.4 | 10b, 10d | 6051 |
| AROH-10h | Phosphor icons through the icon seam (decision 17). Withdrawn by task 7015 | 10b | 6080 |
| 10b amend | The light-mode values of decision 18 | 10b | 6046 |
| AROH-10j | The assistant panel: §8.1, with the chat flag on | 10d | 6216 |
| AROH-11b | The sidebar and the phone drawer are the Metorite nav, with the skin of §8.1 | 10j | 6220 |
| AROH-11c | Settings, the shell bar and the account indent are Metorite: §8.1, §8.4, §8.5 | 11b | 6221 |
| AROH-11g | The box runner command names Aroh on the member's machine: §8.6 | 11c | 6277 |
| AROH-10k | The Lucide icons and icon colours of Metorite: §3.3, §6, decision 24 | 10h | 7015 |

## Appendix A. Ishaan's brief, verbatim (2026-12-11)

Kept word for word, so no detail is lost. The one change: the brief said
"Devin", from the picture. The brand is **Aroh**.

> **Colour palette (dark).** Background `#080E0C`. Surface `#111B17`.
> Elevated `#1B2A22`. Accent `#35D68A`.
>
> **Typography.** Inter or Geist Sans. 30–36px welcome heading. 15–16px card
> titles. 13–14px descriptions. Never use low-contrast grey for essential
> information.
>
> **Visual language.** 12–16px corner radii. Thin, subtle borders instead of
> glowing outlines. Emerald reserved for active states and important
> actions. Consistent 8px spacing system. Lucide icons with consistent stroke
> weights.
>
> **What I'd do differently in light mode.** Background: warm off-white
> (`#F7F9F7`), rather than pure white. Sidebar: slightly tinted surface
> (`#F0F4F1`) with a clear divider. Cards: white surfaces, subtle grey-green
> borders and very soft shadows. Primary green: deep forest green
> (`#087A50`). Accent: fresh emerald (`#20B879`), used sparingly. Text:
> almost-black (`#17211C`) with readable secondary grey (`#59665F`).
>
> | Element | Dark mode | Light mode |
> |---|---|---|
> | Background | `#080E0C` | `#F7F9F7` |
> | Surface | `#111B17` | `#FFFFFF` |
> | Primary text | `#F1F5F2` | `#17211C` |
> | Accent | `#35D68A` | `#087A50` |
> | Borders | `#263B30` | `#DFE7E1` |
>
> **One important UX decision.** Make both themes use exactly the same
> layout, component dimensions, typography and spacing. Only the colour
> tokens, shadows and surface treatments should change. That way, switching
> themes doesn't feel like switching applications. Keep the light mode
> clean, editorial and professional. Keep the dark mode atmospheric and
> slightly more technical. Both should feel like Aroh.
>
> **Build with** gradients, good-quality icons and good-quality text
> accessibility. Everything should look very good. Use the two pictures as
> the bible. Take the new logo from aroh.si. Onboarding takes the gradients
> and button layouts from aroh.si.
>
> | Area | Current problem | Proposed improvement |
> |---|---|---|
> | Sidebar | Too crowded, repetitive descriptions | Compact navigation with clear grouping |
> | Typography | Small, low-contrast text | Strong hierarchy, readable secondary text |
> | Cards | Every card looks identical | More depth, subtle gradients and differentiated icons |
> | Green theme | Too much green outlining | Dark neutral surfaces with restrained emerald accents |
> | Spacing | Dense and visually exhausting | More breathing room between sections |
> | Navigation | Sidebar and dashboard repeat everything | Keep sidebar for navigation, dashboard for discovery |
> | Admin | Looks like another app category | Separate utility-style settings section |
> | Header | Wastes visual space | Search, notifications and profile controls |
