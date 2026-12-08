"use client";

/**
 * The way from the Studio library to the app store (STORE-1, task 5573).
 *
 * With `NEXT_PUBLIC_STUDIO_STORE` on, the ready apps of Aroh moved from this
 * page into the one app store (All apps). This row takes their place. Its
 * button asks the shell to open the one launcher (`openAppStore`). The page
 * never draws a launcher of its own (D89, `navigation_shell.md` §3.2d).
 */
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { productName } from "@/lib/brand";
import { openAppStore } from "@/lib/shell/appStoreFlag";

export const STORE_LINK_LINE = `Ready apps from ${productName()}, and the apps that your team shares, are in the app store.`;
export const STORE_LINK_LABEL = "Browse the app store";
/** The store opens on the ready apps, the section this row stands in for. */
export const STORE_LINK_SECTION = "aroh";

export default function StoreLink() {
  return (
    <section
      aria-label="App store"
      data-studio-store-link=""
      className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-border bg-card px-4 py-3 sm:px-6"
    >
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
        <Icon name="LayoutGrid" size={16} />
      </span>
      {/* A basis keeps the sentence wide: on a phone the button goes under it, not beside it (P2). */}
      <p className="min-w-0 flex-1 basis-56 text-sm text-muted-foreground">{STORE_LINK_LINE}</p>
      <Button variant="secondary" size="md" onClick={() => openAppStore(undefined, STORE_LINK_SECTION)}>
        {STORE_LINK_LABEL}
      </Button>
    </section>
  );
}
