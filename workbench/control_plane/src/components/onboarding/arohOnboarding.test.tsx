/**
 * The Aroh skin of onboarding. AROH-10f (task 6050, `aroh_look.md` §8.3)
 * made the look. AROH-11d (task 6222) made it a skin: Aroh is Metorite with
 * a skin (Ishaan, task 6217, comments 102a275b and 640cbed9). This is the R7
 * fence of both slices.
 *
 * 1. One frame. Both brands draw `OnboardingFrame`, with one layout, one
 *    heading, the same words and the same acts. The Metorite frame is the
 *    frame of before, byte for byte. Task 6341 (Ishaan, 2026-12-16) makes
 *    one exception: the sign-in card, the sign-up form and the no-company
 *    screen have new words and acts in an Aroh build only. Each has one
 *    brand check, and a Metorite build draws the view of before.
 * 2. The skin of Aroh: its lockup, its photographs of the scene in the light
 *    and the dark mode, its tokens and its pill acts. Nothing else differs.
 * 3. The colours of the acts sit in the brand layer of `globals.css`, under
 *    the brand attribute. The shape sits below the layer, and it holds no
 *    colour. Only `OnboardingAct` renders an `ao-` class.
 * 4. The motion of the acts stops for a member who asked for less motion.
 *
 * ⚠️ This file spells no brand colour. It reads each value from the block,
 * because `lib/brandLayer.test.ts` scans this file too.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import Image from "next/image";
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProductMark } from "@/components/ProductMark";
import Button from "@/components/ui/Button";
import { BRAND_ATTRIBUTE } from "@/lib/brand";
import { AA_NORMAL_TEXT } from "@/lib/theme/contrast";

import SignInForm from "../../app/signin/SignInForm";
import CodeForm from "../../app/signin/code/CodeForm";
import SignUpForm from "../../app/signup/SignUpForm";
import { OnboardingFrame, onboardingPictures, type OnboardingScene } from "./OnboardingFrame";
import { OnboardingAct } from "./OnboardingAct";
import { NO_MEMBERSHIP_TITLE, NoMembership, NoMembershipChooserActs } from "./NoMembership";
import styles from "./onboarding.module.css";

// The frame is on in this file: the refresh flag is the one gate of the frame,
// for both brands. `lib/designRefresh.test.ts` holds the flag itself.
vi.mock("@/lib/designRefresh", async (original) => ({
  ...(await original<typeof import("@/lib/designRefresh")>()),
  DESIGN_REFRESH: true,
  onboardingFrameOn: () => true,
}));
// The views render with no router, no session provider and no account list.
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("email=dana%40example.com"),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/signin",
}));
vi.mock("next-auth/react", () => ({
  signIn: () => undefined,
  signOut: () => undefined,
  useSession: () => ({ data: { user: { email: "dana@example.com" } }, status: "authenticated" }),
}));
// Its buttons are ghost rows of the shared list. `AccountSwitcher` owns them.
vi.mock("@/components/AccountSwitcher", () => ({ OrglessAccounts: () => null }));

const read = (relative: string) => readFileSync(fileURLToPath(new URL(relative, import.meta.url)), "utf8");
const CSS = read("../../app/globals.css");
const PUBLIC = fileURLToPath(new URL("../../../public", import.meta.url));

const LAYER = CSS.slice(CSS.indexOf("BRAND-LAYER-START"), CSS.indexOf("BRAND-LAYER-END"));
const START = "AROH-ONBOARDING-START";
const END = "AROH-ONBOARDING-END";
const LAYOUT_START = "AROH-ONBOARDING-LAYOUT-START";
const LAYOUT_END = "AROH-ONBOARDING-LAYOUT-END";
/** A block of the stylesheet, with its comments taken out. */
const blockOf = (start: string, end: string) =>
  CSS.slice(CSS.indexOf(start), CSS.indexOf(end)).replace(/^[\s\S]*?\*\//, "").replace(/\/\*[\s\S]*?\*\//g, "");
/** The colours: the block of the brand layer. */
const COLOURS = blockOf(START, END);
/** The shape and the motion: the block below the layer. */
const LAYOUT = blockOf(LAYOUT_START, LAYOUT_END);

// Built from the attribute name: the brand layer fence lets no other file
// spell the brand selector.
const BRAND = `html[${BRAND_ATTRIBUTE}="aroh"]`;
const HEADS = { light: `${BRAND}.light .rf-frame`, dark: `${BRAND} .rf-frame` } as const;

/** The custom properties of the colour rule whose head is exactly `head`. */
function tokens(head: string): Record<string, string> {
  const start = COLOURS.indexOf(`\n${head} {`);
  if (start === -1) throw new Error(`no \`${head}\` rule`);
  const body = COLOURS.slice(COLOURS.indexOf("{", start) + 1, COLOURS.indexOf("}", start));
  const out: Record<string, string> = {};
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

/** Each rule of a block: its selectors and its body. At-rule lines are dropped. */
function rules(css: string): { selectors: string[]; body: string }[] {
  const flat = css.replace(/@(container|media)[^{]*\{/g, "");
  return [...flat.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    // A comma inside parentheses, as in `:is(button, a)`, does not split a list.
    selectors: m[1].split(/,(?![^(]*\))/).map((s) => s.trim()).filter(Boolean),
    body: m[2],
  }));
}
/** The body of the first layout rule whose one selector is `selector`. */
const layoutRule = (selector: string) =>
  rules(LAYOUT).find((r) => r.selectors.length === 1 && r.selectors[0] === selector)?.body ?? "";

const ACT = ".rf-frame .ao-act.cc-button:is(button, a)";
const MOTION = "@media (prefers-reduced-motion: no-preference) {";
/** The layout block without its motion block, and the motion block alone. It is the last rule. */
const STILL = LAYOUT.slice(0, LAYOUT.indexOf(MOTION));
const MOVING = LAYOUT.slice(LAYOUT.indexOf(MOTION));

/** Each source file of the app that is not a test. */
function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const path = join(dir, e.name);
    if (e.isDirectory()) return sources(path);
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [path] : [];
  });
}

// ── Colour maths, in sRGB ───────────────────────────────────────────────────
type Rgb = [number, number, number];
function hexRgb(value: string): Rgb {
  let h = value.replace("#", "");
  if (h.length === 3) h = [...h].map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb;
}
const linear = (c: number) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
const luminance = ([r, g, b]: Rgb) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
function ratio(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const SCENES: OnboardingScene[] = ["signin", "welcome", "setup"];

/**
 * The Metorite frame, copied here, so the test proves that the Metorite frame
 * does not change by accident. Its base is the frame before AROH-11d
 * (origin/main 602c357e89). Task 6341 changed it on purpose: the soft wash
 * of the accent, and the content on a glass panel (a frost layer under it).
 * The second pass of task 6341 (Ishaan, 2026-12-15) moved the brand into the
 * top of the card, at a 420 px card, with a smaller heading gap.
 */
function MetoriteFrameBefore({
  heading,
  lead,
  children,
  full = false,
}: {
  heading: string;
  lead?: string;
  children?: ReactNode;
  full?: boolean;
}) {
  const picture = "/onboarding/metorite.webp";
  return (
    <div data-design-refresh="" className={`rf-frame relative flex ${full ? "min-h-dvh" : "min-h-full"} lg:gap-4 lg:p-4`}>
      <div className={styles.wash} aria-hidden="true" />
      <div className="relative flex w-full flex-col lg:w-1/2">
        <div className="relative h-36 overflow-hidden lg:hidden" aria-hidden="true">
          <Image src={picture} alt="" fill priority sizes="100vw" className="object-cover" />
          <div className="rf-band-fade absolute inset-0" />
        </div>
        <div className="flex flex-1 items-center px-4 pb-12 pt-4 sm:px-10 lg:pt-8">
          <div className={`${styles.panel} mx-auto w-full max-w-[420px] onboarding-enter`}>
            <div className={styles.frost} aria-hidden="true" />
            <div className={styles.body}>
              <div data-brand-row="" className={styles.cardBrand}>
                <span className="rf-tile" aria-hidden="true">
                  <ProductMark size={18} mode="dark" />
                </span>
                <span className="rf-wordmark">Metorite</span>
              </div>
              {createElement("h1", { className: "rf-display" }, heading)}
              {lead && <p className="rf-lead">{lead}</p>}
              {children && <div className="mt-6">{children}</div>}
            </div>
          </div>
        </div>
      </div>
      <div className="rf-panel relative hidden overflow-hidden lg:block lg:w-1/2" aria-hidden="true">
        <Image src={picture} alt="" fill priority sizes="50vw" className="object-cover" />
      </div>
    </div>
  );
}

/** The frame of a brand, in a scene. */
function frameOf(brand: "" | "aroh", scene: OnboardingScene = "welcome") {
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
  return renderToStaticMarkup(
    <OnboardingFrame full scene={scene} heading="Set up your company" lead="Signed in">
      <p>form</p>
    </OnboardingFrame>,
  );
}

/** The brand row of the frame: on the page for the chooser, and at the top of a card. */
const BRAND_ROW = /<div data-brand-row=""[^>]*>[\s\S]*?<\/div>/;
/** The markup without the brand row of the frame: the lockup of a brand is skin. */
function withoutBrandRow(html: string): string {
  return html.replace(BRAND_ROW, "");
}
/** The Terms and Privacy line of the card. It is skin too: a brand with no pages has none. */
function withoutLegal(html: string): string {
  return html.replace(/<p data-legal=""[^>]*>[\s\S]*?<\/p>/, "");
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("1. one frame for both brands", () => {
  it("Metorite: the frame of before, byte for byte, in each scene", () => {
    const before = renderToStaticMarkup(
      <MetoriteFrameBefore full heading="Set up your company" lead="Signed in">
        <p>form</p>
      </MetoriteFrameBefore>,
    );
    for (const scene of SCENES) expect(frameOf("", scene), scene).toBe(before);
  });

  it("Aroh: the same layout, with only the brand row and the pictures changed", () => {
    // Take out the two skin parts. What is left is the same markup.
    const shape = (html: string) => {
      return withoutBrandRow(html)
        .replace(/(<img[^>]*>)+/g, "PICTURE")
        .replace(/(<link rel="preload"[^>]*>)+/g, "PRELOAD");
    };
    expect(frameOf("aroh")).toMatch(BRAND_ROW);
    expect(shape(frameOf("aroh"))).toBe(shape(frameOf("")));
  });

  it("is the one frame: no second onboarding frame, and no check of the look in it", () => {
    expect(existsSync(fileURLToPath(new URL("./ArohOnboardingFrame.tsx", import.meta.url)))).toBe(false);
    const SRC = fileURLToPath(new URL("../..", import.meta.url));
    for (const path of sources(SRC)) expect(readFileSync(path, "utf8"), path).not.toMatch(/ArohOnboardingFrame|data-aroh-onboarding/);
    // The frame reads the brand key for the skin only: the lockup and the pictures.
    expect(read("./OnboardingFrame.tsx")).not.toContain("arohLook");
  });

  it("Aroh: the code view has the words and the acts of Metorite, and the three new views are Aroh only", () => {
    const google = { id: "google", label: "Continue with Google" } as const;
    const microsoft = { id: "microsoft-entra-id", label: "Continue with Microsoft" } as const;
    const email = { id: "resend", label: "Email me a sign-in code", kind: "email" } as const;
    const views = {
      signin: () => <SignInForm providers={[google, microsoft, email]} />,
      code: () => <CodeForm />,
      setup: () => <SignUpForm providers={[google, microsoft]} />,
      noCompany: () => <NoMembership email="dana@example.com" onCheckAgain={async () => undefined} />,
    };
    /** The visible text of a view: its words, in order, with the markup taken out. */
    const words = (html: string) =>
      withoutLegal(withoutBrandRow(html))
        .replace(/<svg[\s\S]*?<\/svg>/g, " ")
        .replace(/<[^>]+>/g, " ")
        .replace(/\b(Aroh|Metorite)\b/g, "BRAND")
        .replace(/\s+/g, " ")
        .trim();
    const controls = (html: string) => withoutLegal(html).match(/<(button|a|input|select|textarea)\b/g)?.length ?? 0;
    // Task 6341 (Ishaan, 2026-12-16): the new onboarding of sign-in, the
    // sign-up form and the no-company screen is Aroh only. Each of the three
    // views has one brand check, and the default brand draws the view of
    // before. The code view is still one view for both brands.
    const arohOnly: Record<string, [string, string]> = {
      signin: ["Sign in with your work account.", "Sign in or start your company."],
      setup: ["Create your organization", "Create your company"],
      noCompany: [NO_MEMBERSHIP_TITLE, "Start my company on BRAND"],
    };
    for (const [name, view] of Object.entries(views)) {
      vi.stubEnv("NEXT_PUBLIC_BRAND", "");
      const metorite = renderToStaticMarkup(view());
      vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
      const aroh = renderToStaticMarkup(view());
      expect(aroh, name).toContain('class="rf-frame');
      const own = arohOnly[name];
      if (own) {
        expect(words(metorite), name).toContain(own[0]);
        expect(words(aroh), name).toContain(own[1]);
        expect(words(metorite), name).not.toContain(own[1]);
        continue;
      }
      expect(words(aroh), name).toBe(words(metorite));
      expect(controls(aroh), name).toBe(controls(metorite));
    }
    // The no-company heading is the fact, in both brands. No notice, no other title.
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const noCompany = renderToStaticMarkup(views.noCompany());
    // Task 6341: the heading greets, and never says what the person is not.
    // Ishaan, 2026-12-15: with no first name it names the product.
    expect(noCompany.split(/<h1\b[^>]*>/)[1]?.split("</h1>")[0]).toBe("Welcome to Aroh");
    expect(noCompany).not.toMatch(/not a member/i);
    expect(noCompany).not.toContain("data-onboarding-notice");
  });

  it("each onboarding view has one brand check at most, and only the views of task 6341", () => {
    // The skin lives in OnboardingFrame (the brand key) and OnboardingAct (the pill).
    // A view that reads the look again is a fork (task 6217).
    for (const f of ["../../app/signin/code/CodeForm.tsx", "../../app/signup/SignupOffActs.tsx"]) {
      expect(read(f), f).not.toMatch(/arohLook|NEXT_PUBLIC_BRAND|brand\(\)|OnboardingNotice/);
    }
    // Task 6341 (Ishaan, 2026-12-16): the new onboarding is Aroh only, so a
    // Metorite build draws the views of before. Each of these views has ONE
    // check, at its top, that picks the Aroh arm or the view of before.
    for (const f of ["../../app/signin/SignInForm.tsx", "../../app/signup/SignUpForm.tsx", "./NoMembership.tsx"]) {
      const src = read(f);
      expect(src.match(/arohLook\(\)/g)?.length, f).toBe(1);
      expect(src, f).not.toMatch(/NEXT_PUBLIC_BRAND|brand\(\)|OnboardingNotice/);
    }
    // The signup-off page adds "Back to start" and "Sign out" in an Aroh
    // build only (task 6341): one check in the frame and one on the card.
    // `signupOff.aroh.test.tsx` renders both brands.
    const off = read("../../app/signup/page.tsx");
    expect(off.match(/<SignupOffActs\b/g)?.length).toBe(2);
    expect(off.match(/arohLook\(\)/g)?.length).toBe(2);
  });
});

describe("2. the skin of Aroh", () => {
  it("draws the Aroh lockup, named for assistive technology, and no tile", () => {
    const html = frameOf("aroh");
    const brandRow = html.match(BRAND_ROW)?.[0] ?? "";
    expect(brandRow).toMatch(/<svg[^>]*role="img"[^>]*aria-label="Aroh"[^>]*data-aroh-lockup=""/);
    expect(brandRow).not.toContain("rf-tile");
    expect(brandRow).not.toContain("rf-wordmark");
  });

  it("shows the photograph of the scene, and the night field in dark mode, in the band and the panel", () => {
    const photos = { signin: "sky", welcome: "meadow", setup: "aura" } as const;
    for (const scene of SCENES) {
      const imgs = frameOf("aroh", scene).match(/<img[^>]*>/g) ?? [];
      // Two for the band, two for the panel: one of each mode.
      expect(imgs, scene).toHaveLength(4);
      expect(imgs.filter((i) => i.includes("rf-pic-light") && i.includes(`aroh%2F${photos[scene]}.webp`)), scene).toHaveLength(2);
      expect(imgs.filter((i) => i.includes("rf-pic-dark") && i.includes("aroh%2Fnight.webp")), scene).toHaveLength(2);
    }
    // Light, the default mode of Aroh, loads first. The dark picture loads lazily.
    const welcome = frameOf("aroh");
    expect(welcome.match(/<link rel="preload"[^>]*meadow\.webp/g)).toHaveLength(2);
    expect(welcome).not.toMatch(/<link rel="preload"[^>]*night\.webp/);
    // The stylesheet hides the picture of the other mode.
    expect(CSS).toMatch(/html\.light \.rf-pic-dark,\s*html:not\(\.light\) \.rf-pic-light \{\s*display: none;/);
  });

  it("keeps a photograph for each scene and mode under public/, and a person with no session can load it", () => {
    const proxy = read("../../proxy.ts");
    for (const scene of SCENES) {
      const p = onboardingPictures("aroh", scene);
      for (const path of [p.light, p.dark]) {
        expect(existsSync(`${PUBLIC}${path}`), path).toBe(true);
        expect(proxy, path).toContain(`"${path}",`);
      }
    }
    expect(new Set(SCENES.map((s) => onboardingPictures("aroh", s).light)).size).toBe(3);
    // Metorite: one picture for every scene and both modes.
    const one = "/onboarding/metorite.webp";
    for (const scene of SCENES) expect(onboardingPictures("", scene)).toEqual({ light: one, dark: one });
  });
});

describe("3. the colours of the acts stay in the brand layer, and the shape holds no colour", () => {
  it("keeps the colour block in the brand layer and the shape block below it, each once", () => {
    expect(LAYER).toContain(START);
    expect(LAYER).toContain(END);
    expect(LAYER).not.toContain(LAYOUT_START);
    expect(CSS.split(START).length).toBe(2);
    expect(CSS.split(LAYOUT_START).length).toBe(2);
    expect(CSS.indexOf(LAYOUT_START)).toBeGreaterThan(CSS.indexOf("BRAND-LAYER-END"));
  });

  it("the colour block is two rules, dark and light, each with the same --ao- values", () => {
    const all = rules(COLOURS);
    expect(all.map((r) => r.selectors)).toEqual([[HEADS.dark], [HEADS.light]]);
    for (const rule of all) {
      const props = [...rule.body.matchAll(/(?<![\w-])([\w-]+)\s*:/g)].map((m) => m[1]);
      expect(props.length).toBeGreaterThan(10);
      for (const p of props) expect(p.startsWith("--ao-"), p).toBe(true);
    }
    expect(Object.keys(tokens(HEADS.light)).sort()).toEqual(Object.keys(tokens(HEADS.dark)).sort());
  });

  it("the shape block holds no colour: each one is a value of the colour block", () => {
    expect(LAYOUT).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch|oklab|color-mix)\(/i);
    for (const m of LAYOUT.matchAll(/var\((--ao-[\w-]+)\)/g)) {
      expect(Object.keys(tokens(HEADS.dark)), m[1]).toContain(m[1]);
    }
  });

  it("starts each shape selector with the frame and an ao- class, so it matches only an act in the frame", () => {
    const all = rules(LAYOUT);
    expect(all.length).toBeGreaterThan(8);
    for (const rule of all) for (const s of rule.selectors) expect(s, s).toMatch(/^(\.rf-frame \.ao-(act|seed)\b|\.ao-act-label$)/);
  });

  it("only OnboardingAct renders an ao- class, and only in the frame, so a Metorite page has none", () => {
    const SRC = fileURLToPath(new URL("../..", import.meta.url));
    const hits = sources(SRC)
      .filter((path) => /(?<![\w-])ao-(frame|photo|veil|grid|brand|copy|display|lead|card|act|seed)\b/.test(readFileSync(path, "utf8")))
      .map((path) => path.slice(SRC.length).replaceAll("\\", "/"))
      .sort();
    expect(hits).toEqual(["components/onboarding/OnboardingAct.tsx"]);
    expect(read("./OnboardingAct.tsx")).toMatch(/if \(!arohLook\(\) \|\| !onboardingFrameOn\(\)\) \{\s+return \(\s+<Button \{\.\.\.rest\}/);
  });

  it("sets no accent token, so a member's accent still wins", () => {
    for (const t of ["--primary", "--primary-fill", "--primary-foreground", "--primary-text", "--ring", "--sidebar-primary"]) {
      expect(COLOURS + LAYOUT, t).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("an act is a pill, 48 px tall, that wraps its label and grows", () => {
    // Task 6341: 48 px, the height of a field and of each provider button, so
    // the controls of a card read as one column. The 36 px seed and its 6 px
    // inset fill it exactly.
    const act = layoutRule(ACT);
    expect(act).toContain("--button-radius: 999px;");
    expect(act).toContain("min-height: 3rem;");
    expect(act).toContain("height: auto;");
    expect(act).toContain("white-space: normal;");
    expect(LAYOUT).not.toMatch(/white-space:\s*nowrap|text-overflow\s*:/);
    const seed = layoutRule(".rf-frame .ao-seed");
    expect(seed).toContain("border-radius: 50%;");
    expect(seed).toContain("width: 2.25rem;");
    // The pill comes after the 48 px act rule of the frame, with the same weight, so it wins.
    expect(CSS.indexOf(`${ACT} {`)).toBeGreaterThan(CSS.indexOf(".rf-frame button.w-full:not("));
  });

  it("the text of each solid act passes 4.5 : 1, in both modes", () => {
    for (const mode of ["light", "dark"] as const) {
      const t = tokens(HEADS[mode]);
      const pair = (fg: string, bg: string) => ratio(hexRgb(t[fg]), hexRgb(t[bg]));
      expect(pair("--ao-pill-ink", "--ao-pill"), mode).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-seed-ink", "--ao-seed"), mode).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
      expect(pair("--ao-off-ink", "--ao-off"), mode).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });

  it("forced colours: each act gets a real edge", () => {
    const start = LAYOUT.indexOf("@media (forced-colors: active) {");
    expect(start).toBeGreaterThan(-1);
    const block = LAYOUT.slice(start, LAYOUT.indexOf(MOTION));
    expect(block).toContain(`${ACT} {\n    border: 1px solid ButtonText;`);
    expect(block).toMatch(/:disabled \.ao-seed \{\s+border-color: GrayText;/);
    expect([...LAYOUT.matchAll(/@media ([^{]+)\{/g)].map((m) => m[1].trim()).sort()).toEqual([
      "(forced-colors: active)",
      "(prefers-reduced-motion: no-preference)",
    ]);
    expect(LAYOUT.slice(0, start) + MOVING).not.toMatch(/\b(CanvasText|ButtonText|Highlight|GrayText)\b/);
  });
});

describe("4. the motion stops for a member who asked for less", () => {
  it("keeps each transition, and each transform of a hover or a press, in the no-preference block", () => {
    expect(LAYOUT.split(MOTION).length).toBe(2);
    expect(COLOURS + STILL).not.toMatch(/(?<![\w-])(animation|transition)(-[\w-]+)?\s*:/);
    for (const rule of rules(STILL)) {
      if (rule.selectors.some((s) => /:hover|:active/.test(s))) expect(rule.body, rule.selectors[0]).not.toMatch(/(?<![\w-])transform\s*:/);
    }
    expect(MOVING).toMatch(/transform: translateX\(3px\);/);
    expect(MOVING).toMatch(/transform: translateY\(1px\) scale\(0\.985\);/);
    const moved = [...MOVING.matchAll(/transition:\s*([^;]+);/g)].map((m) => m[1].trim().split(/\s+/)[0]);
    expect(moved.length).toBeGreaterThan(0);
    for (const p of moved) expect(p).toBe("transform");
    expect(COLOURS + LAYOUT).not.toContain("@keyframes");
  });
});

describe("5. one control, one main act", () => {
  it("default brand: an act is the shared Button, byte for byte", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(renderToStaticMarkup(<OnboardingAct>x</OnboardingAct>)).not.toContain("ao-");
    expect(renderToStaticMarkup(<OnboardingAct type="submit">Verify code</OnboardingAct>)).toBe(
      renderToStaticMarkup(
        <Button type="submit" size="lg" className="w-full">
          Verify code
        </Button>,
      ),
    );
    expect(
      renderToStaticMarkup(
        <OnboardingAct rank="second" variant="ghost" className="mt-2 w-full" title="t">
          Check again
        </OnboardingAct>,
      ),
    ).toBe(
      renderToStaticMarkup(
        <Button variant="ghost" size="lg" className="mt-2 w-full" title="t">
          Check again
        </Button>,
      ),
    );
  });

  it("Aroh: the main act is the primary with the seed, and a second act has none", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const main = renderToStaticMarkup(<OnboardingAct>Continue</OnboardingAct>);
    expect(main).toContain('data-variant="primary"');
    expect(main).toMatch(/class="[^"]*\bw-full ao-act"/);
    expect(main).toMatch(/class="ao-seed" aria-hidden="true"/);
    const second = renderToStaticMarkup(
      <OnboardingAct rank="second" variant="ghost">
        Check again
      </OnboardingAct>,
    );
    expect(second).toContain('data-variant="secondary"');
    expect(second).not.toContain("ao-seed");
    expect(second).toMatch(/class="[^"]*\bao-act"/);
  });

  it("Aroh: a loading main act keeps its label in place and spins in the seed", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const html = renderToStaticMarkup(<OnboardingAct loading>Continue</OnboardingAct>);
    expect(html).toMatch(/^<button[^>]*><span class="ao-act-label">Continue<\/span><span class="ao-seed"/);
    expect(html.match(/animate-spin/g)?.length).toBe(1);
    expect(html).toMatch(/<button[^>]*\sdisabled=""/);
    expect(html).toContain('aria-busy="true"');
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(renderToStaticMarkup(<OnboardingAct loading>Continue</OnboardingAct>)).toBe(
      renderToStaticMarkup(
        <Button loading size="lg" className="w-full">
          Continue
        </Button>,
      ),
    );
  });

  it("Aroh: the main act draws one glyph, the seed, and no icon of the caller", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    for (const loading of [false, true]) {
      const plain = renderToStaticMarkup(<OnboardingAct loading={loading}>Go</OnboardingAct>);
      const iconed = renderToStaticMarkup(<OnboardingAct icon="UserPlus" loading={loading}>Go</OnboardingAct>);
      expect(iconed).toBe(plain);
    }
    vi.stubEnv("NEXT_PUBLIC_BRAND", "");
    expect(renderToStaticMarkup(<OnboardingAct icon="UserPlus">Go</OnboardingAct>)).not.toBe(renderToStaticMarkup(<OnboardingAct>Go</OnboardingAct>));
  });

  it("Aroh: each rendered view has one main act at most", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const mains = (html: string) => html.match(/data-variant="primary"/g)?.length ?? 0;
    const google = { id: "google", label: "Continue with Google" } as const;
    const microsoft = { id: "microsoft-entra-id", label: "Continue with Microsoft" } as const;
    const email = { id: "resend", label: "Email me a sign-in code", kind: "email" } as const;
    // Task 6341 (Ishaan, 2026-12-15): Google and Microsoft carry EQUAL weight,
    // so neither is the main act. With the email path, its act is the one main
    // act. With the providers alone, the view has none, and two equal doors.
    for (const providers of [[google, microsoft, email], [email], [microsoft, email]]) {
      expect(mains(renderToStaticMarkup(<SignInForm providers={providers} />)), providers.map((p) => p.id).join()).toBe(1);
    }
    for (const providers of [[google], [google, microsoft]]) {
      const html = renderToStaticMarkup(<SignInForm providers={providers} />);
      expect(mains(html), providers.map((p) => p.id).join()).toBe(0);
      expect(html.match(/data-variant="secondary"/g)?.length, providers.map((p) => p.id).join()).toBe(providers.length);
    }
    expect(mains(renderToStaticMarkup(<CodeForm />))).toBe(1);
    // The email field has a visible label, "Email", and no second name.
    const withEmail = renderToStaticMarkup(<SignInForm providers={[email]} />);
    expect(withEmail).toMatch(/<label for="signin-email"[^>]*>Email<\/label>/);
    expect(withEmail).toContain('id="signin-email"');
    expect(renderToStaticMarkup(<CodeForm />)).toContain('aria-label="Sign-in code"');
    // Before the signup answer comes, the Start card is a placeholder: its
    // main act is a disabled button with no link (review, task 6341).
    const waiting = renderToStaticMarkup(<NoMembership email="dana@example.com" onCheckAgain={async () => undefined} />);
    expect(mains(waiting)).toBe(1);
    expect(waiting).not.toContain('href="/signup"');
    const noCompany = renderToStaticMarkup(<NoMembershipChooserActs email="dana@example.com" onCheckAgain={async () => undefined} offerSignup="show" />);
    expect(mains(noCompany)).toBe(1);
    // Task 6341: the main act starts a company. It is a link to `/signup`.
    const mainAct = noCompany.match(/<(button|a)\b[^>]*data-variant="primary"[^>]*>([\s\S]*?)<\/\1>/);
    expect(mainAct?.[1]).toBe("a");
    expect(mainAct?.[0]).toContain('href="/signup"');
    expect(mainAct?.[2]).toContain("Create my company");
    expect(mains(renderToStaticMarkup(<SignUpForm providers={[google, microsoft]} />))).toBe(1);
  });

  it("each view gives the main rank to one act, in the source too", () => {
    // Task 6341: the providers draw through `ProviderButtons`, each a second
    // act. The form act of the view is the one main act.
    expect(read("./ProviderButtons.tsx").match(/<OnboardingAct\b/g)?.length).toBe(1);
    expect(read("./ProviderButtons.tsx")).toContain('rank="second"');
    expect(read("./ProviderButtons.tsx")).not.toContain('rank="main"');
    // Task 6341: the Aroh arm of each view, after its marker. The arm of the
    // default brand is the view of before.
    const arohArm = (f: string) => read(f).split("// ══ The Aroh ")[1] ?? "";
    for (const f of ["../../app/signin/SignInForm.tsx", "../../app/signup/SignUpForm.tsx"]) {
      const src = arohArm(f);
      expect(src, f).toContain("<ProviderButtons");
      // Sign-in: the email act. Sign-up: the submit, and "Continue with
      // email" when the email path is the only door (task 6341).
      expect(src.match(/<OnboardingAct\b/g)?.length, f).toBe(f.includes("signup") ? 2 : 1);
    }
    const welcome = arohArm("./NoMembership.tsx");
    // Task 6341: "Create my company" is the main act. "Copy a message for
    // your admin" is a second act, and the main one when signup is off.
    expect(welcome.match(/<OnboardingAct\b/g)?.length).toBe(2);
    expect(welcome.match(/rank=\{joinIsMain \? "main" : "second"\}/g)?.length).toBe(1);
    expect(read("../../app/signin/code/CodeForm.tsx").match(/<OnboardingAct\b/g)?.length).toBe(1);
  });
});
