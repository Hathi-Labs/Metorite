"use client";

/**
 * The onboarding frame of the design refresh (AROH-8, Metorite task 4947,
 * stage 8a). Sign-in, the email code, the "no organization" page and the
 * form that creates an organization render inside it, only when
 * `NEXT_PUBLIC_DESIGN_REFRESH=1`.
 *
 * The same layout serves both brands. Only the mark (`ProductMark`), the
 * name (`productName()`), the picture and the colours differ.
 *
 * Layout (Ishaan, 2026-12-02: clean, minimal, little text): a white page, the
 * brand tile and name at the top left, one short headline, at most one line
 * under it, and one act. On a wide screen the brand picture fills a rounded
 * panel on the right. On a phone it is a short band at the top.
 *
 * The mark is never black. It is white on a tile of the accent.
 *
 * The pictures were made with Gemini 2.5 Flash Image on Vertex AI
 * (metorite-513907), for this frame. They are decoration, so `alt` is empty.
 *
 * The frame is a `div`: the app shell already gives the page its `main`.
 * The frame is light (`useForceLight`), and the member's own mode is kept for
 * every other screen.
 *
 * One frame for both brands (AROH-11d, task 6222). An Aroh build draws this
 * same layout. Only the skin differs: the Aroh lockup in place of the tile and
 * the name, the Aroh photographs of the scene (the sky, the meadow or the
 * aura, and the night field in dark mode), the colour tokens, and the pill
 * acts of `OnboardingAct`. An Aroh build keeps the member's colour mode
 * (`useForceLight` is a no-op there).
 *
 * The glass (task 6341, a welcoming first run). A soft wash of the accent
 * fills the page, and the content sits on a frosted panel (`GlassPanel`).
 * Each colour is a shared token at an opacity (`onboarding.module.css`), so
 * it holds in light and dark, in both brands, and under a member's accent.
 * The content rises in once, only when the member did not ask for less motion.
 */
import Image from "next/image";
import type { ReactNode } from "react";

import { ProductMark } from "@/components/ProductMark";
import { ArohLockup } from "@/components/ArohLockup";
import { useForceLight } from "@/components/onboarding/ForcedLight";
import { brand, productName } from "@/lib/brand";

import styles from "./onboarding.module.css";

/** The three moments of onboarding. In an Aroh build each has its own photograph. */
export type OnboardingScene = "signin" | "welcome" | "setup";

/** The picture of each brand, under `public/onboarding/`. */
export function onboardingPicture(key: string): string {
  return key === "aroh" ? "/onboarding/aroh.webp" : "/onboarding/metorite.webp";
}

/**
 * The pictures of the onboarding frame, for the light and the dark mode.
 * Aroh has a photograph for each scene (from aroh-web `brand/backgrounds/`):
 * the sky for sign-in, the meadow for the welcome, the green aura for the
 * set-up, and the night field for each scene in dark mode. Metorite has one
 * picture for both modes and every scene, so the frame draws it once.
 */
export function onboardingPictures(key: string, scene: OnboardingScene): { light: string; dark: string } {
  if (key !== "aroh") {
    const one = onboardingPicture(key);
    return { light: one, dark: one };
  }
  const light = scene === "signin" ? "sky" : scene === "welcome" ? "meadow" : "aura";
  return { light: `/onboarding/aroh/${light}.webp`, dark: "/onboarding/aroh/night.webp" };
}

/**
 * The picture of the frame. One picture is one image. A pair is two images,
 * and the stylesheet shows the one of the colour mode (`rf-pic-light`,
 * `rf-pic-dark`), so the server needs no mode. Light is the default mode of
 * Aroh, so only its picture loads first. The dark picture loads lazily: a
 * hidden lazy image does not load.
 */
function FramePicture({ pictures, sizes }: { pictures: { light: string; dark: string }; sizes: string }) {
  if (pictures.light === pictures.dark) {
    return <Image src={pictures.light} alt="" fill priority sizes={sizes} className="object-cover" />;
  }
  return (
    <>
      <Image src={pictures.light} alt="" fill priority sizes={sizes} className="rf-pic-light object-cover" />
      <Image src={pictures.dark} alt="" fill sizes={sizes} className="rf-pic-dark object-cover" />
    </>
  );
}

/**
 * The pictures of the Home band (AROH-8 stage 8b), for the light and the
 * dark mode. Aroh has a sunlit meadow and a night field. Metorite has one
 * picture for both, so the two paths are equal and the page draws it once.
 */
export function homePictures(key: string): { light: string; dark: string } {
  if (key === "aroh") return { light: "/onboarding/aroh-home.webp", dark: "/onboarding/aroh-home-dark.webp" };
  const one = onboardingPicture(key);
  return { light: one, dark: one };
}

/**
 * A glass panel of onboarding (task 6341): a frost layer, and the content
 * above it. The frost is a sibling of the content, never its ancestor, so a
 * `position: fixed` child of the content stays placed by the window (the
 * containing-block rule, `onboarding.module.css`).
 */
export function GlassPanel({ className = "", bodyClassName, children }: { className?: string; bodyClassName?: string; children?: ReactNode }) {
  return (
    <div className={`${styles.panel} ${className}`.trim()}>
      <div className={styles.frost} aria-hidden="true" />
      <div className={bodyClassName ?? styles.body}>{children}</div>
    </div>
  );
}

export function OnboardingFrame({
  heading,
  lead,
  children,
  full = false,
  scene = "signin",
  wide = false,
}: {
  heading: ReactNode;
  lead?: ReactNode;
  children?: ReactNode;
  /** Fill the viewport. False inside the app shell, which sizes the page. */
  full?: boolean;
  /** The moment of onboarding. It picks the Aroh photograph. Metorite has one picture. */
  scene?: OnboardingScene;
  /**
   * One wide column with no picture panel (the chooser of the no-company
   * screen, task 6341). The heading stands on the wash, and the children
   * bring their own glass cards. The phone band stays.
   */
  wide?: boolean;
}) {
  // A no-op in an Aroh build, so the hook order is the same for both brands.
  useForceLight();
  const name = productName();
  const key = brand().key;
  const pictures = onboardingPictures(key, scene);
  return (
    <div
      data-design-refresh=""
      className={`rf-frame relative flex ${full ? "min-h-dvh" : "min-h-full"} lg:gap-4 lg:p-4`}
    >
      <div className={styles.wash} aria-hidden="true" />
      <div className={`relative flex w-full flex-col${wide ? "" : " lg:w-1/2"}`}>
        <div className="relative h-36 overflow-hidden lg:hidden" aria-hidden="true">
          <FramePicture pictures={pictures} sizes="100vw" />
          <div className="rf-band-fade absolute inset-0" />
        </div>
        <div className="flex items-center gap-2.5 px-6 pt-6 sm:px-10">
          {key === "aroh" ? (
            // The Aroh lockup of AROH-10c: the mark and the word, as the brand
            // draws them (task 6142). It follows the colour mode.
            <ArohLockup height={32} label={name} />
          ) : (
            <>
              <span className="rf-tile" aria-hidden="true">
                <ProductMark size={18} mode="dark" />
              </span>
              <span className="rf-wordmark">{name}</span>
            </>
          )}
        </div>
        <div className="flex flex-1 items-center px-4 pb-12 pt-8 sm:px-10">
          {wide ? (
            <div className={`mx-auto w-full max-w-[760px] ${styles.enter}`}>
              <div className="px-2 text-center">
                <h1 className="rf-display">{heading}</h1>
                {lead && <p className="rf-lead">{lead}</p>}
              </div>
              {children && <div className={lead ? "mt-10" : undefined}>{children}</div>}
            </div>
          ) : (
            <GlassPanel className={`mx-auto w-full max-w-[440px] ${styles.enter}`}>
              <h1 className="rf-display">{heading}</h1>
              {lead && <p className="rf-lead">{lead}</p>}
              {children && <div className="mt-8">{children}</div>}
            </GlassPanel>
          )}
        </div>
      </div>
      {!wide && (
        <div className="rf-panel relative hidden overflow-hidden lg:block lg:w-1/2" aria-hidden="true">
          <FramePicture pictures={pictures} sizes="50vw" />
        </div>
      )}
    </div>
  );
}
