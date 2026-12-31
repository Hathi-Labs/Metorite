"use client";

// The menu: four entries, one list, for both brands. The entries come from
// `lib/nav.ts`. On a phone it is one row under the mark.

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { productName } from "@/lib/brand";
import { entryFor, NAV } from "@/lib/nav";
import { ProductMark } from "../ProductMark";
import Account from "./Account";
import { Icon } from "./Icon";
import s from "./ui.module.css";

export default function Sidebar({ aiFault, passkeys }: { aiFault?: ReactNode; passkeys?: boolean }) {
  const here = entryFor(usePathname() ?? "/");
  return (
    <aside className={s.side}>
      <a href="/" className={s.brand}>
        <ProductMark />
        <span>
          {productName()} <span>Operator</span>
        </span>
      </a>
      <nav aria-label="Sections">
        {NAV.map((e) => (
          <a key={e.key} href={e.href} aria-current={here?.key === e.key ? "page" : undefined}>
            <Icon name={e.icon} />
            <span>{e.label}</span>
            {e.key === "ai" && aiFault}
          </a>
        ))}
      </nav>
      <Account passkeys={passkeys} />
    </aside>
  );
}
