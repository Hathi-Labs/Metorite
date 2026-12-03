import type { ReactNode } from "react";
import "./globals.css";

import { DEFAULT_THEME, bootScript } from "@/lib/theme";
import ProviderAlert from "./ProviderAlert";
import { brand, brandAttributes } from "@/lib/brand";

export const metadata = {
  // AROH-3: the names come from the brand (`lib/brand.ts`).
  title: brand().console_name,
  description: `Staff-only customer management for ${brand().product_name}.`,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // 🔴 `suppressHydrationWarning` is required, not decorative. The boot script
    // below rewrites `data-theme` before React hydrates, so the server's markup
    // and the client's DOM legitimately differ on this one attribute. Without
    // it React logs a hydration mismatch on every page load.
    // AROH-3d: `brandAttributes()` adds `data-brand` only for a brand that is
    // not Metorite, so a Metorite page renders the same <html> as before.
    <html lang="en" data-theme={DEFAULT_THEME} suppressHydrationWarning {...brandAttributes()}>
      <head>
        {/* Applies the stored theme BEFORE first paint. Without this the page
            renders dark and snaps to light, which reads as the app breaking. */}
        <script dangerouslySetInnerHTML={{ __html: bootScript() }} />
      </head>
      <body>
        {/* 🔴 The vendor alert, on EVERY page (2026-09-28). Here and not in
            `Shell`, because only four pages use `Shell` and the other five
            draw `Header` themselves. It draws nothing without a session, so
            `/login` stays bare. */}
        <ProviderAlert />
        {children}
      </body>
    </html>
  );
}
