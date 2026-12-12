"use client";

/**
 * "Open the page": the public page of a live form, in a new tab (WF-3e, task 6094). The preview
 * runs no script, so only the page shows one question at a time. The address comes from the server.
 */

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { getFormsApi } from "../../lib/forms/formsApi";

export default function PageLink({ formId, token }: { formId: string; token?: string | null }) {
  const key = `${formId}:${token ?? ""}`;
  const [page, setPage] = useState<{ key: string; url: string } | null>(null);
  useEffect(() => {
    let live = true;
    getFormsApi()
      .embed(formId)
      .then((e) => live && setPage({ key, url: e.hosted_url }))
      .catch(() => {}); // A link that does not load is no link. Share says why.
    return () => {
      live = false;
    };
  }, [formId, key]);
  if (page?.key !== key) return null;
  return (
    <Button variant="ghost" size="sm" icon="ExternalLink" href={page.url} target="_blank" rel="noopener noreferrer">
      Open the page
    </Button>
  );
}
