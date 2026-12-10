"use client";

/**
 * The Aroh onboarding frame (AROH-10f, Metorite task 6050, `aroh_look.md`
 * §8.3). Sign-in, the email code, the "no organization" page and the form
 * that creates an organization take the look of aroh.si: a photograph as the
 * ground, the text on it, and the form in a glass card.
 *
 * `OnboardingFrame` renders this component, only in a build with BRAND=aroh.
 * No other file imports it, so onboarding keeps one frame.
 *
 * Every colour is in the Aroh onboarding block of the brand layer in
 * `globals.css`, under the class `aroh-onboarding`. The `ao-` classes are the
 * layout, below the layer, with no colour. This file holds the two paths of
 * the photograph. The stylesheet picks the path for the colour mode, so the
 * browser loads one photograph and the server needs no mode.
 *
 * The photographs are decoration. They carry no text alternative.
 *
 * The frame is a `div`: the app shell already gives the page its `main`.
 * The frame follows the member's colour mode. It never forces light.
 */
import type { CSSProperties, ReactNode } from "react";

import { ProductMark } from "@/components/ProductMark";
import { productName } from "@/lib/brand";

/** The three moments of onboarding. Each one has its own photograph. */
export type OnboardingScene = "signin" | "welcome" | "setup";

const PHOTOS = "/onboarding/aroh";

/**
 * The photographs of a scene, from aroh-web `brand/backgrounds/`. Light: the
 * sky for sign-in, the meadow for the welcome, the green aura for the set-up.
 * Dark: the night field for each scene.
 */
export function arohOnboardingPhotos(scene: OnboardingScene): { light: string; dark: string } {
  const light = scene === "signin" ? "sky" : scene === "welcome" ? "meadow" : "aura";
  return { light: `${PHOTOS}/${light}.webp`, dark: `${PHOTOS}/night.webp` };
}

export function ArohOnboardingFrame({
  heading,
  lead,
  children,
  full,
  scene,
}: {
  heading: ReactNode;
  lead?: ReactNode;
  children?: ReactNode;
  /** Fill the viewport. False inside the app shell, which sizes the page. */
  full: boolean;
  scene: OnboardingScene;
}) {
  const photos = arohOnboardingPhotos(scene);
  const paths = {
    "--ao-photo-light": `url("${photos.light}")`,
    "--ao-photo-dark": `url("${photos.dark}")`,
  } as CSSProperties;
  return (
    <div data-aroh-onboarding={scene} className={`ao-frame aroh-onboarding ${full ? "min-h-dvh" : "min-h-full"}`} style={paths}>
      <div className="ao-photo" aria-hidden="true" />
      <div className="ao-veil" aria-hidden="true" />
      <div className="ao-grid">
        <div className="ao-brand">
          <ProductMark size={28} />
          <span>{productName()}</span>
        </div>
        <div className="ao-copy">
          <h1 className="ao-display">{heading}</h1>
          {lead && <p className="ao-lead">{lead}</p>}
        </div>
        {children && <div className="ao-card">{children}</div>}
      </div>
    </div>
  );
}
