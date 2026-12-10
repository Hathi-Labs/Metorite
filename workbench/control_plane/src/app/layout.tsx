import type { Metadata, Viewport } from "next";
import { DM_Sans, Geist, Geist_Mono, Inter, Source_Serif_4 } from "next/font/google";
import "./globals.css";
import { GLASS_LOOK, LOOK_ATTRIBUTE } from "@/lib/theme/look";

// The app's two faces, reached through `--font-app` / `--font-app-mono`.
// next/font self-hosts and subsets them, so no request ever leaves for
// Google. Inter, Roboto and Roboto Mono were loaded here until 2026-08-31 —
// they existed only to dress the Fluent and Material themes, and went with
// them, taking three font downloads off every first paint.
const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

// The glass look's face off Apple devices (D143): Inter, the closest open
// relative of SF Pro. `preload: false`, so a page in the classic look never
// fetches it. A browser downloads a face only when text uses it.
const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  preload: false,
  display: "swap",
});

// The Aroh brand's type (AROH-9c, task 5941): Source Serif for display and DM
// Sans for body, from the 2026-12 guide. `preload: false`, so a Metorite page
// never fetches them. They apply only to an Aroh build, by the data-brand attribute (the
// brand layer of globals.css), and a browser downloads a face only when text
// uses it.
const sourceSerif = Source_Serif_4({
  variable: "--font-source-serif",
  subsets: ["latin"],
  weight: ["300", "400", "600"],
  preload: false,
  display: "swap",
});

const dmSans = DM_Sans({
  variable: "--font-dm-sans",
  subsets: ["latin"],
  preload: false,
  display: "swap",
});

import AppShell from "@/components/AppShell";
import StagingBand from "@/components/StagingBand";
import { deployTitle } from "@/lib/deploy/deployEnv";
import { brand, brandAttributes } from "@/lib/brand";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import Providers from "@/components/Providers";
import { UndoProvider } from "@/components/UndoProvider";
import { ToastProvider } from "@/components/ui/Toast";
import InstallNudge from "@/lib/shell/InstallNudge";
import UpdateNotice from "@/lib/shell/UpdateNotice";
import { themeBootScript } from "@/lib/theme/boot";

export const metadata: Metadata = {
  // WS-38 S-7: "[Staging] Metorite" on the staging box, unchanged elsewhere.
  // AROH-3: every name here comes from the brand (`lib/brand.ts`).
  title: deployTitle(brand().product_name),
  applicationName: brand().product_name,
  description: brand().description,
  // iPhone reads these, not the manifest, to open from the home screen as an
  // app. `apple-icon.png` (a file beside this one) is its icon.
  appleWebApp: { capable: true, title: brand().product_name, statusBarStyle: "black-translucent" },
  formatDetection: { telephone: false },
  // The tab and home-screen icons are files beside this one (`favicon.ico`,
  // `icon.svg`, `apple-icon.png`) and `manifest.ts`. `brand/make_icons.py`
  // makes the rasters from the transparent master.
};

// Default mobile-friendly viewport. ViewModeProvider widens this to a desktop
// width at runtime when the user explicitly requests the desktop layout.
// iOS keyboard zoom is prevented via text-[16px] on mobile textareas instead
// of viewport restrictions, so pinch-zoom remains available.
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

const fontVariables = [geistSans.variable, geistMono.variable, inter.variable, sourceSerif.variable, dmSans.variable]
  .filter(Boolean)
  .join(" ");

// Glass is the only look (D149), so the server renders the attribute on
// every page and nothing takes it off.
const lookAttributes = { [LOOK_ATTRIBUTE]: GLASS_LOOK };

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${fontVariables} h-full antialiased`}
      {...lookAttributes}
      // AROH-3d: `data-brand` only for a brand that is not Metorite, so a
      // Metorite page renders the same <html> as before (`lib/brand.ts`).
      {...brandAttributes()}
      // AROH-8 stage 8b: the warm shell, only when the refresh flag is on.
      // With the flag off the <html> carries no mark (`designRefresh.ts`).
      data-refresh={DESIGN_REFRESH ? "" : undefined}
    >
      <body className="h-full bg-background text-foreground antialiased">
        {/* Applies the stored density and accent before anything paints, so
            neither flashes its default for a frame. There is no theme to
            apply — `globals.css` carries the one look. Mirrors how
            next-themes handles the light/dark class. */}
        <script dangerouslySetInnerHTML={{ __html: themeBootScript() }} />
        {/* WS-27ak(3) — THE confirmation channel, mounted once and above
            everything. Outside `Providers` on purpose: a toast needs no
            session, no theme context and no access decision, and a mutation
            that fails while any of those are re-resolving is exactly when it
            must still be able to say so. It must also outlive the surface that
            raised it — a panel that closes on save is the ordinary case — so it
            cannot live inside a page. Fenced by `conformance.test.ts` rule 8:
            without the provider every `useToast()` call site degrades to a
            silent no-op and no other test in the tree would go red. */}
        {/* WS-38 S-7: renders nothing on production. */}
        <StagingBand />
        <ToastProvider>
          {/* "Metorite is updating", instead of a 502 (navigation_shell.md
              §7.3, owner directive 2026-10-05). Inside the toast provider,
              because it speaks through the toast. OUTSIDE `Providers` for the
              toast's own reason: it must speak while session and access are
              failing to resolve, which is exactly what an update looks like. */}
          <UpdateNotice />
          {/* The home-screen invitation on a phone. Renders nothing. */}
          <InstallNudge />
          {/* Undo/redo, mounted once for the whole product (owner directive,
              2026-08-31). Inside the toast provider because a failed undo
              reports through it, and OUTSIDE `Providers` for the same reason
              the toast is: reverting a change must keep working while session
              or access context is re-resolving. A surface opts in by calling
              `useUndoScope()`; one that never does simply has an empty stack
              and disabled buttons. */}
          <UndoProvider>
            <Providers>
              <AppShell>{children}</AppShell>
            </Providers>
          </UndoProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
