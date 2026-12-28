"use client";

/**
 * The deep link of an API connection (FLOW-5, `integrations_console.md`
 * §3.11.4): `/integrations?view=apis&connect=zoho_books`. The chat gives it to
 * an admin, and the bell will too.
 *
 * It opens the "Connect an API" dialog once, and the address then drops
 * `connect`. It starts no sign-in: the admin clicks. A member who cannot manage
 * connections reads "Ask an admin to connect it again." and gets no button.
 * `lib/apiConnect.ts` holds each decision. This file only draws it.
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useCachedResource } from "@/lib/useCachedResource";

import * as api from "../lib/api";
import { ASK_ADMIN_LINE, SALESFORCE_PROVIDER, connectAsk, connectStep, withoutConnect } from "../lib/apiConnect";
import { connectionAct, sourceName } from "../lib/connectionActs";
import { ConnectApiModal } from "./ApiConnect";
import { BOOKS_STATUS_KEY } from "./ApiKeysView";
import { SALESFORCE_STATUS_KEY } from "./CatalogView";
import { invalidateConnections } from "./ConnectionsView";

export default function ConnectFromLink({
  accessLoading,
  canManage,
  onAddApi,
}: {
  accessLoading: boolean;
  canManage: boolean;
  /** "Add another API" of the dialog. */
  onAddApi: () => void;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const ask = connectAsk(search);
  const view = search.get("view");
  const [shown, setShown] = useState<{ provider: string; step: "open" | "ask_admin"; view: string | null } | null>(null);
  const [seen, setSeen] = useState<string | null>(null);

  // Read only for the link, and while its dialog is open.
  const reads = canManage && (ask !== null || shown?.step === "open");
  const books = useCachedResource(reads ? BOOKS_STATUS_KEY : null, api.getBooksStatus);
  const salesforce = useCachedResource(reads ? SALESFORCE_STATUS_KEY : null, api.getSalesforceStatus);
  const asksSalesforce = (ask ?? shown?.provider) === SALESFORCE_PROVIDER;
  const target = asksSalesforce ? salesforce : books;
  const step = ask ? connectStep({ accessLoading, canManage, status: target.data, failed: Boolean(target.error) }) : null;

  const key = ask && step !== "wait" && step !== "failed" ? search.toString() : null;
  if (key !== null && key !== seen) {
    setSeen(key);
    setShown(ask && (step === "open" || step === "ask_admin") ? { provider: ask, step, view } : null);
  } else if (ask === null && seen !== null) {
    // The same link works again after the address dropped it.
    setSeen(null);
  }
  useEffect(() => {
    if (key === null) return;
    router.replace(withoutConnect(pathname || "/integrations", search), { scroll: false });
  }, [key, pathname, router, search]);

  if (step === "failed" && ask) {
    return (
      <p role="alert" className="shrink-0 border-b border-border px-4 py-2 text-xs text-destructive">
        The state of {sourceName(ask)} did not load. Reload the page to try again.
      </p>
    );
  }
  if (shown?.step === "ask_admin") {
    // The words belong to the view of the link. `agents` is where the page sends a member without the feature.
    if (canManage || (view !== shown.view && view !== "agents")) return null;
    return (
      <p role="status" className="shrink-0 border-b border-border px-4 py-2 text-xs text-foreground" data-connect-ask="">
        {sourceName(shown.provider)}: {ASK_ADMIN_LINE}
      </p>
    );
  }
  if (shown?.step !== "open" || !canManage) return null;
  // The dialog waits for the Zoho Books status, so its row never reads "Connect" first.
  if (books.data === undefined && !books.error) return null;
  // Salesforce opens on its form only while it asks for a sign-in. A live one shows its state.
  const sf = salesforce.data;
  const live = sf ? connectionAct(sf, "Salesforce", sf.status !== null)?.kind === "manage" : false;
  return (
    <ConnectApiModal
      focus={shown.provider === SALESFORCE_PROVIDER && !live ? SALESFORCE_PROVIDER : null}
      status={books.data ?? null}
      onClose={() => {
        setShown(null);
        invalidateConnections();
      }}
      onCustom={() => {
        setShown(null);
        onAddApi();
      }}
    />
  );
}
