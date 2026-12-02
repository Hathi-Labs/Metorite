"use client";

/**
 * The onboarding frame of the design refresh (AROH-8, Metorite task 4947,
 * stage 8a). Sign-in, the email code, the "no organization" page and the
 * form that creates an organization render inside it, only when
 * `NEXT_PUBLIC_DESIGN_REFRESH=1`.
 *
 * The same layout serves both brands. Only the mark (`ProductMark`), the
 * name (`productName()`) and the colours (`globals.css`, the `.rf-` rules and
 * the brand layer) differ.
 *
 * Layout: the name at the top left, one bold headline in the left columns,
 * and the work below it. On a wide screen the brand mark floats large on the
 * right. It appears once per view, so the header shows it only on a narrow
 * screen, where the large one is hidden.
 *
 * The frame is a `div`: the app shell already gives the page its `main`.
 *
 * The frame is light (`useForceLight`), and the member's own mode is kept for
 * every other screen.
 */
import type { ReactNode } from "react";

import { ProductMark } from "@/components/ProductMark";
import { useForceLight } from "@/components/onboarding/ForcedLight";
import { productName } from "@/lib/brand";

export function OnboardingFrame({
  heading,
  lead,
  children,
  full = false,
}: {
  heading: ReactNode;
  lead?: ReactNode;
  children: ReactNode;
  /** Fill the viewport. False inside the app shell, which sizes the page. */
  full?: boolean;
}) {
  useForceLight();
  const name = productName();
  return (
    <div
      data-design-refresh=""
      className={`rf-frame relative isolate flex flex-col overflow-hidden ${full ? "min-h-dvh" : "min-h-full"}`}
    >
      <header className="relative z-10 flex items-center gap-2.5 px-[max(5vw,16px)] pt-7">
        <span className="lg:hidden">
          <ProductMark size={28} />
        </span>
        <span className="rf-wordmark">{name}</span>
      </header>
      <div className="relative z-10 mx-auto grid w-full max-w-[1320px] flex-1 grid-cols-1 items-center gap-10 px-[max(5vw,16px)] py-10 lg:grid-cols-12">
        <div className="w-full max-w-[560px] lg:col-span-6">
          <h1 className="rf-display">{heading}</h1>
          {lead && <p className="rf-lead">{lead}</p>}
          <div className="mt-8">{children}</div>
        </div>
        <div aria-hidden="true" className="hidden justify-center lg:col-span-5 lg:col-start-8 lg:flex">
          <div className="rf-drift">
            <ProductMark size={360} />
          </div>
        </div>
      </div>
    </div>
  );
}
