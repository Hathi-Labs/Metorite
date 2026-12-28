import type { ReactNode } from "react";

import { productName } from "@/lib/brand";
import { ProductMark } from "../ProductMark";
import s from "./login.module.css";

/** The frame of a page with no menu: one panel in the centre, for both brands.
 *  The sign-in pages use it, and the last-resort error page. */
export default function SignIn({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <main className={s.center}>
      <section className={s.panel}>
        <div className={s.brand}>
          <ProductMark />
          {productName()} <span>Operator</span>
        </div>
        <h1>{title ?? "Sign in"}</h1>
        {children}
      </section>
    </main>
  );
}
