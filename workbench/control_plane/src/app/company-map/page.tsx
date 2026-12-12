"use client";

/**
 * `/company-map` (MAP-2, task 5811, `proactive_agent.md` §13.10). The pane is
 * `preview` in `lib/nav.ts`, and the gateway answers 404 while
 * `COMPANY_MAP_ORGS` does not hold the org. The page then says that the map is
 * not on. `useSearchParams` needs the `Suspense`, or the build fails.
 */

import { Suspense } from "react";

import CompanyMap from "./components/CompanyMap";

export default function CompanyMapPage() {
  return (
    <Suspense fallback={null}>
      <CompanyMap />
    </Suspense>
  );
}
