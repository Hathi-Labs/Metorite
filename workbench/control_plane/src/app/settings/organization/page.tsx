"use client";

/**
 * Organisation — the admin destination for the company (D49).
 *
 * A thin route wrapper. The surface itself is `./OrganizationAdmin`, which owns
 * the seven tabs (`launch_surface.md` §6.2 and §12): Members & roles · Seat
 * assignments · Branding · Requests · Email · Usage · Company details.
 *
 * Separate from the component so the route stays a route: this file's only job
 * is to say what lives at `/settings/organization`, and the tab surface can be
 * rendered from somewhere else — a test, a future shell — without dragging a
 * Next page along with it.
 */

import { Suspense } from "react";

import OrganizationAdmin from "./OrganizationAdmin";

export default function OrganizationPage() {
  // `OrganizationAdmin` reads `?tab=` (PAR-1), which needs a Suspense boundary at build.
  return (
    <Suspense fallback={null}>
      <OrganizationAdmin />
    </Suspense>
  );
}
