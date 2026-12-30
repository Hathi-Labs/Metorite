"use client";

/**
 * One line of the sign-up form for a person who can join a company in place of
 * making one (SGN-4d-2, task 6947). The join screen is at `/`.
 *
 * It reads the list after the form is there. A fault, a slow answer and "none"
 * all draw nothing, so this never stops a sign-up. It stands under the main act,
 * so a late answer moves nothing. Both sign-up forms draw it.
 *
 * Fence: `joinInstead.test.tsx`.
 */
import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { readCompanies, type OpenCompany } from "@/lib/joinCompany";

export function JoinInsteadLine({ companies }: { companies: OpenCompany[] }) {
  if (companies.length === 0) return null;
  return (
    <div data-join-instead="" className="mt-4 text-center text-xs text-muted-foreground">
      <p className="text-balance [overflow-wrap:anywhere]">
        {companies.length === 1 ? <bdi>{companies[0].name}</bdi> : `${companies.length} companies here`}{" "}
        {companies.length === 1 ? "lets" : "let"} people with your address join.
      </p>
      <Button variant="text" href="/" className="mt-1 font-medium text-primary">
        Join instead
      </Button>
    </div>
  );
}

export function JoinInstead() {
  const [companies, setCompanies] = useState<OpenCompany[]>([]);
  useEffect(() => {
    let live = true;
    void readCompanies().then((said) => {
      if (live && said.answer === "choose") setCompanies(said.companies);
    });
    return () => {
      live = false;
    };
  }, []);
  return <JoinInsteadLine companies={companies} />;
}
