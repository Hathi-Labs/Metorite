"use client";

// What a credit COSTS — the saved commercial frame (migration 017, H-42).
//
// 🔴 **This panel is the one place a money assumption becomes a FACT.** The
// cockpit below explores what-ifs in component state; this panel's Save is
// an explicit POST that writes `credit_price`, and everything on the page
// seeds from what it wrote. One saved frame means two operators read the
// SAME margins — before this, each typed their own and disagreed.
//
// 🔴 **Billing never reads what this saves.** A call bills credits; the
// tier card owns how many (D67). This number converts rupees to credits
// when somebody BUYS them — today that is a bank transfer verified by an
// operator, who grants the credits on the customer's page.
//
// ⚠️ **INSERT with history, never an edit** — the tier_rate_card
// discipline. A past sale stays readable against the price that sold it.

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { CreditPrice as Price } from "@/lib/contract";
import { formatDate } from "@/lib/format";
import { chipClass } from "@/lib/tone";
import { FORM } from "@/lib/words";
import { plain } from "@/lib/plain";
import Plain from "@/app/Plain";

/** "1.500000" → "1.5" — the wire is exact, the input box is for humans. */
function trim(s: string): string {
  return s.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

export default function CreditPrice({ price }: { price: Price | null }) {
  const router = useRouter();
  const [formOpen, setFormOpen] = useState(price === null);
  const [inr, setInr] = useState(trim(price?.inrPerCredit ?? ""));
  const [fx, setFx] = useState(trim(price?.usdToInr ?? ""));
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  const p = Number(price?.inrPerCredit);
  const example =
    price && Number.isFinite(p) && p > 0
      ? Math.floor(5000 / p).toLocaleString("en-IN")
      : null;

  async function save() {
    setBusy(true);
    setResult(null);
    try {
      const res = await fetch("/api/operator/catalog/credit-price", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          inr_per_credit: inr.trim(),
          usd_to_inr: fx.trim(),
        }),
      });
      const text = await res.text();
      setResult({
        ok: res.ok,
        text: res.ok
          ? "Saved. The margins on this page now read from it."
          : `The Console refused: ${text}`,
      });
      if (res.ok) router.refresh();
    } catch {
      setResult({
        ok: false,
        text: plain("The Console did not answer. The price did not save — check the network and try again."),
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>What a credit costs</h2>
        <p>
          The rupee price of <strong>one credit</strong><Plain> — the number a bank
          transfer is converted with — and the ₹/$ planning rate the margins
          below use. Billing burns credits either way; this prices the
          credits themselves. Saving is a commercial act: it needs
          an admin, and every save keeps history.
        </Plain></p>
      </div>

      {price ? (
        <p className="resultline">
          1 credit = ₹{trim(price.inrPerCredit)} · $1 = ₹{trim(price.usdToInr)}
          {price.effectiveFrom &&
            plain(` — since ${formatDate(price.effectiveFrom)}`)}
          {example && (
            <>
              . A customer who pays ₹5,000 by transfer buys{" "}
              <strong>{example} credits</strong><Plain> — grant them on the
              customer&apos;s page.
            </Plain></>
          )}
        </p>
      ) : (
        <p className="resultline">
          {/* ⚠️ The chip, and NOT the explanation. The board's headline
              directly below states what an unsaved credit price blocks, and
              this panel used to say it again in its own words — two
              statements of one fact, three inches apart. The panel that holds
              the fix keeps the label; the headline keeps the reason. */}
          <span className={chipClass("warn")}>not set</span> A bank transfer
          has no official number of credits until this is saved, and no page
          can show money in rupees.
        </p>
      )}

      {formOpen ? (
        <div className="setup">
          <div className="formrow">
            <div className="field">
              <label htmlFor="cp-inr">One credit is ₹</label>
              <input
                id="cp-inr"
                inputMode="decimal"
                value={inr}
                onChange={(e) => setInr(e.target.value)}
                placeholder="1"
              />
            </div>
            <div className="field">
              <label htmlFor="cp-fx">One dollar is ₹</label>
              <input
                id="cp-fx"
                inputMode="decimal"
                value={fx}
                onChange={(e) => setFx(e.target.value)}
                placeholder="88"
              />
              <span className="field-hint">
                a planning rate for margins, not a live feed
              </span>
            </div>
          </div>
          <div className="job-actions">
            <button
              type="button"
              disabled={busy || !inr.trim() || !fx.trim()}
              title={
                !inr.trim() || !fx.trim()
                  ? "Fill both boxes above. A credit price needs the rupee " +
                    "value and the planning rate together."
                  : "Save what one credit costs. Every margin on this page " +
                    "is worked out from it."
              }
              onClick={save}
            >
              {busy ? FORM.busy : "Save the credit price"}
            </button>
            {price && (
              /* ⚠️ **"Cancel", never "Close", and `secondary`, never
                 `linklike`.** `words.ts` forbids a Close beside a Save by
                 name — the two read as a pair of ways to leave, and only one
                 of them keeps the typed values. This surface broke that rule
                 while the file stating it sat two directories away. */
              <button
                type="button"
                className="secondary"
                title="Leave the boxes as they were saved and lose what you typed."
                onClick={() => setFormOpen(false)}
              >
                {FORM.cancel}
              </button>
            )}
          </div>
          {result && (
            <p className={result.ok ? "result ok" : "result err"}>
              {result.text}
            </p>
          )}
        </div>
      ) : (
        <button
          type="button"
          className="setupbtn"
          onClick={() => setFormOpen(true)}
        >
          Change the credit price
        </button>
      )}
    </section>
  );
}
