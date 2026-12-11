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
 * ⚠️ An Aroh build draws `ArohOnboardingFrame` in its place (AROH-10f, task
 * 6050, `aroh_look.md` §8.3): the photographs, the glass card and the pill
 * buttons of aroh.si. This file stays the one frame that a page imports.
 * `scene` picks the photograph there. The layout below does not read it.
 */
import Image from "next/image";
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import { ProductMark } from "@/components/ProductMark";
import { ArohOnboardingFrame, type OnboardingScene } from "@/components/onboarding/ArohOnboardingFrame";
import { useForceLight } from "@/components/onboarding/ForcedLight";
import { arohLook, brand, productName } from "@/lib/brand";

/** The picture of each brand, under `public/onboarding/`. */
export function onboardingPicture(key: string): string {
  return key === "aroh" ? "/onboarding/aroh.webp" : "/onboarding/metorite.webp";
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
 * A fact that the person must read before the acts, such as "no company" or
 * "signup is off". It goes in the card, above the acts. The place of the
 * heading is for the title of the page, not for a message (owner, 2026-12-11,
 * task 6050).
 */
export function OnboardingNotice({ children }: { children: ReactNode }) {
  return (
    <p role="status" data-onboarding-notice="" className="flex items-start gap-2 text-left text-sm font-medium text-foreground">
      <Icon name="Info" size={16} className="mt-0.5 shrink-0" />
      <span>{children}</span>
    </p>
  );
}

export function OnboardingFrame({
  heading,
  lead,
  children,
  full = false,
  scene = "signin",
}: {
  heading: ReactNode;
  lead?: ReactNode;
  children?: ReactNode;
  /** Fill the viewport. False inside the app shell, which sizes the page. */
  full?: boolean;
  /** The moment of onboarding. Only the Aroh look reads it, for its photograph. */
  scene?: OnboardingScene;
}) {
  // A no-op in an Aroh build, so the hook order is the same for both brands.
  useForceLight();
  // The one heading element of onboarding. Each frame gives its own class.
  const title = (className: string) => <h1 className={className}>{heading}</h1>;
  if (arohLook()) {
    return (
      <ArohOnboardingFrame title={title} lead={lead} full={full} scene={scene}>
        {children}
      </ArohOnboardingFrame>
    );
  }
  const name = productName();
  const picture = onboardingPicture(brand().key);
  return (
    <div
      data-design-refresh=""
      className={`rf-frame flex ${full ? "min-h-dvh" : "min-h-full"} lg:gap-4 lg:p-4`}
    >
      <div className="flex w-full flex-col lg:w-1/2">
        <div className="relative h-36 overflow-hidden lg:hidden" aria-hidden="true">
          <Image src={picture} alt="" fill priority sizes="100vw" className="object-cover" />
          <div className="rf-band-fade absolute inset-0" />
        </div>
        <div className="flex items-center gap-2.5 px-6 pt-6 sm:px-10">
          <span className="rf-tile" aria-hidden="true">
            <ProductMark size={18} mode="dark" />
          </span>
          <span className="rf-wordmark">{name}</span>
        </div>
        <div className="flex flex-1 items-center px-6 pb-12 pt-10 sm:px-10">
          <div className="mx-auto w-full max-w-[380px]">
            {title("rf-display")}
            {lead && <p className="rf-lead">{lead}</p>}
            {children && <div className="mt-8">{children}</div>}
          </div>
        </div>
      </div>
      <div className="rf-panel relative hidden overflow-hidden lg:block lg:w-1/2" aria-hidden="true">
        <Image src={picture} alt="" fill priority sizes="50vw" className="object-cover" />
      </div>
    </div>
  );
}
