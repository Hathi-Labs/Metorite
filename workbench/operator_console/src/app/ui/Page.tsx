// The frame of every page: the menu, the top bar and the content.
//
// 🔴 `origin` is required, and the banner of sample or missing data is drawn
// HERE. A page that drew its own banner could forget it, and the one that
// forgets is the one that shows sample numbers.

import { Suspense, type ReactNode } from "react";

import { passkeyWord } from "@/lib/passkeySignin";
import { faultMark } from "@/lib/providerHealth";
import { readProviderHealth } from "@/lib/read";
import { staffSession } from "@/lib/session";
import { type Origin, provenanceBanner } from "@/lib/source";
import Find from "./Find";
import Guide from "./Guide";
import { Notice } from "./Layout";
import Sidebar from "./Sidebar";
import { Fault } from "./Tabs";
import Tip from "./Tip";
import s from "./ui.module.css";

export default function Page({
  title,
  back,
  origin,
  note,
  children,
}: {
  /** The title, in the top bar. It shows once, so the content repeats nothing. */
  title?: string;
  /** For a record page: the list that it belongs to. The record's own
   *  `PageHead` then holds the title. */
  back?: { href: string; label: string };
  origin: Origin;
  note?: string;
  children: ReactNode;
}) {
  const banner = provenanceBanner(origin, note);
  return (
    <div className={s.app}>
      <Sidebar
        passkeys={passkeyWord() === "on"}
        aiFault={
          <Suspense fallback={null}>
            <AiFault />
          </Suspense>
        }
      />
      <div className={s.body}>
        <header className={s.top}>
          {title && <h1>{title}</h1>}
          {back && <a href={back.href}>{back.label}</a>}
          <Find />
          <Guide />
        </header>
        <main className={s.page}>
          {banner && <Notice tone={banner.tone}>{banner.text}</Notice>}
          {children}
        </main>
      </div>
      <Tip />
    </div>
  );
}

/** How many vendors need a person now, beside the AI entry on every page.
 *
 * 🔴 On every page, because nobody opens AI to check: DeepSeek held -0.05 USD
 * for two days and all AI failed (2026-09-28). A failure of this read draws
 * nothing. It must never take a page down. */
async function AiFault() {
  let mark = null;
  try {
    const session = await staffSession();
    if (!session.ok) return null;
    const health = await readProviderHealth({ authToken: session.authToken });
    if (health.origin === "live") mark = faultMark(health.data);
  } catch {
    return null;
  }
  return mark && <Fault mark={mark} />;
}

/** The staff gate is not configured, so nobody can sign in at all. */
export function Unconfigured() {
  return (
    <Page title="Not configured" origin="live">
      <Notice tone="danger">
        The staff gate is not configured on this deployment, so nobody can sign in. Set it server-side and reload.
      </Notice>
    </Page>
  );
}
