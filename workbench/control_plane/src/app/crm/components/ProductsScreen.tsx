"use client";

/**
 * Products (CRX 10f-1, task 6199): a member picks a product and reads its prices,
 * the newest start first, with the price of today marked. The member adds a price
 * from today or later, changes a price that has not started, or sends one Excel
 * price list. A price that has started stays as it is: its "New price" opens the
 * form to add one in its place. The page mounts it while `prices` of
 * `GET /crm/mode` is true. The product list reads 50 products a page, by SKU,
 * and a search keeps the SKUs that hold its text.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";

import { CrmError, TRY_AGAIN } from "../lib/api";
import { pictureIssue } from "../lib/forms/landing";
import * as pr from "../lib/prices";
import type { CatalogPage, CatalogProduct, Price, PriceProblem } from "../lib/prices";
import { FileButton } from "./ImportCard";
import { Card, STATE_ROW } from "./SettingsCards";

const CURRENCIES = pr.PRICE_CURRENCIES.map((c) => ({ value: c, label: c }));
const STATE_WORDS = { today: "Price of today", later: "Starts later", past: "Past" } as const;
const STATE_TONES = { today: "success", later: "info", past: "neutral" } as const;

/** The values of the price form. `id` is set for a change of a price that has not started. */
export type PriceDraft = {
  id: string | null;
  updated_at: string | null;
  amount: string;
  currency: string;
  valid_from: string;
  valid_to: string;
};

/** A new price, from today, in the currency of *from* when it is given. */
export function newDraft(today: string, from?: Price): PriceDraft {
  return { id: null, updated_at: null, amount: from?.amount ?? "", currency: from?.currency ?? "INR", valid_from: today, valid_to: "" };
}

/** The draft of a change of a price that has not started. */
export function changeDraft(price: Price): PriceDraft {
  return {
    id: price.id,
    updated_at: price.updated_at,
    amount: price.amount,
    currency: price.currency,
    valid_from: price.valid_from,
    valid_to: price.valid_to ?? "",
  };
}

function PriceForm({
  draft,
  today,
  busy,
  onChange,
  onSave,
  onCancel,
}: {
  draft: PriceDraft;
  today: string;
  busy: boolean;
  onChange: (next: PriceDraft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const ok = pr.amountOk(draft.amount) && draft.valid_from >= today && (!draft.valid_to || draft.valid_to >= draft.valid_from);
  return (
    <form
      className="flex flex-wrap items-end gap-2 px-4 py-3"
      aria-label={draft.id ? "Change the price" : "New price"}
      onSubmit={(e) => {
        e.preventDefault();
        if (ok && !busy) onSave();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") onCancel();
      }}
    >
      <label className="flex min-w-0 flex-col gap-1 text-xs text-muted-foreground">
        Price
        <Input
          autoFocus
          inputSize="sm"
          inputMode="decimal"
          className="w-32"
          value={draft.amount}
          placeholder="1250.00"
          onChange={(e) => onChange({ ...draft, amount: e.target.value })}
        />
      </label>
      <div className="flex flex-col gap-1 text-xs text-muted-foreground">
        <span>Currency</span>
        <SelectButton
          label="Currency"
          widthClass="w-24"
          value={draft.currency}
          options={CURRENCIES}
          onChange={(currency) => onChange({ ...draft, currency })}
        />
      </div>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Starts
        <Input
          inputSize="sm"
          type="date"
          min={today}
          value={draft.valid_from}
          onChange={(e) => onChange({ ...draft, valid_from: e.target.value })}
        />
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Ends (optional)
        <Input
          inputSize="sm"
          type="date"
          min={draft.valid_from}
          value={draft.valid_to}
          onChange={(e) => onChange({ ...draft, valid_to: e.target.value })}
        />
      </label>
      <div className="flex items-center gap-1">
        <Button type="submit" size="sm" loading={busy} disabled={!ok}>
          {draft.id ? "Save the change" : "Add the price"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function PriceRow({ price, busy, onEdit }: { price: Price; busy: boolean; onEdit: (draft: PriceDraft, from: Price) => void }) {
  const state = pr.priceState(price);
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
      <div className="flex min-w-0 flex-1 basis-48 flex-wrap items-center gap-2">
        <span className="text-sm font-medium tabular-nums text-foreground">{pr.priceText(price)}</span>
        <Badge tone={STATE_TONES[state]} size="sm">
          {STATE_WORDS[state]}
        </Badge>
      </div>
      <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
        From {price.valid_from}
        {price.valid_to ? ` to ${price.valid_to}` : ""}
      </span>
      {price.started ? (
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => onEdit(newDraft("", price), price)}>
          New price
        </Button>
      ) : (
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => onEdit(changeDraft(price), price)}>
          Change
        </Button>
      )}
    </li>
  );
}

/** The prices of one product, drawn from props only. */
export function PricesView({
  product,
  prices,
  today,
  draft,
  busy,
  error,
  onEdit,
  onDraft,
  onSave,
  onCancel,
}: {
  product: CatalogProduct;
  prices: Price[] | null;
  today: string;
  draft: PriceDraft | null;
  busy: boolean;
  error: string | null;
  onEdit: (draft: PriceDraft) => void;
  onDraft: (draft: PriceDraft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  return (
    <Card
      title={`Prices of ${product.name}`}
      note="A price that has started stays as it is. To change it, add a new price from today or a later day."
      action={
        draft === null ? (
          <Button size="sm" icon="Plus" disabled={busy || prices === null} onClick={() => onEdit(newDraft(today))}>
            New price
          </Button>
        ) : null
      }
    >
      {error && (
        <p className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
        </p>
      )}
      {draft && <PriceForm draft={draft} today={today} busy={busy} onChange={onDraft} onSave={onSave} onCancel={onCancel} />}
      {prices === null ? (
        !error && (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        )
      ) : prices.length === 0 ? (
        <p className="px-4 py-3 text-xs text-muted-foreground">This product has no price yet. Add one.</p>
      ) : (
        <ul className="divide-y divide-border/60 border-t border-border/60">
          {prices.map((p) => (
            <PriceRow key={p.id} price={p} busy={busy} onEdit={(d) => onEdit(d.id ? d : { ...d, valid_from: today })} />
          ))}
        </ul>
      )}
    </Card>
  );
}

/**
 * The HSN or SAC code and the GST rate of one product (CRX 10f-3, task 7511). The values of
 * now always show, also above the open form, so a change of somebody else is never hidden.
 */
export function TaxView({
  product,
  draft,
  busy,
  error,
  onDraft,
  onSave,
}: {
  product: CatalogProduct;
  draft: pr.TaxDraft | null;
  busy: boolean;
  error: string | null;
  onDraft: (draft: pr.TaxDraft | null) => void;
  onSave: () => void;
}) {
  const ok = draft !== null && pr.hsnOk(draft.hsn_sac) && Object.keys(pr.taxChanges(draft)).length > 0;
  const bad = draft !== null && !pr.hsnOk(draft.hsn_sac);
  return (
    <Card
      title={`GST of ${product.name}`}
      note="A new quote takes this code and this rate. A quote that exists keeps its own."
      action={
        draft === null ? (
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => onDraft(pr.taxDraft(product))}>
            Change
          </Button>
        ) : null
      }
    >
      <dl className="flex flex-wrap gap-x-8 gap-y-2 px-4 py-3 text-sm">
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">HSN or SAC code</dt>
          <dd className="tabular-nums text-foreground">{product.hsn_sac ?? "No code"}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">GST rate</dt>
          <dd className="tabular-nums text-foreground">{product.gst_rate === null ? "No rate" : `${product.gst_rate}%`}</dd>
        </div>
      </dl>
      {error && (
        <p className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
        </p>
      )}
      {draft && (
        <form
          className="flex flex-wrap items-end gap-2 border-t border-border/60 px-4 py-3"
          aria-label="Change the GST fields"
          onSubmit={(e) => {
            e.preventDefault();
            if (ok && !busy) onSave();
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape" && !busy) onDraft(null);
          }}
        >
          <label className="flex min-w-0 flex-col gap-1 text-xs text-muted-foreground">
            HSN or SAC code
            <Input
              autoFocus
              inputSize="sm"
              inputMode="numeric"
              className="w-32"
              maxLength={8}
              value={draft.hsn_sac}
              placeholder="8485"
              aria-invalid={bad}
              aria-describedby="product-hsn-rule"
              onChange={(e) => onDraft({ ...draft, hsn_sac: e.target.value })}
            />
          </label>
          <div className="flex flex-col gap-1 text-xs text-muted-foreground">
            <span>GST rate</span>
            <SelectButton
              label="GST rate"
              widthClass="w-36"
              value={draft.gst_rate}
              options={pr.GST_OPTIONS}
              onChange={(gst_rate) => onDraft({ ...draft, gst_rate })}
            />
          </div>
          <div className="flex items-center gap-1">
            <Button type="submit" size="sm" loading={busy} disabled={!ok}>
              Save
            </Button>
            <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => onDraft(null)}>
              Cancel
            </Button>
          </div>
          <p id="product-hsn-rule" className={`basis-full text-xs ${bad ? "text-destructive" : "text-muted-foreground"}`}>
            The code is 4, 6 or 8 digits. No code and no rate are possible too.
          </p>
        </form>
      )}
    </Card>
  );
}

/** The picture of one product (OI-6b-5a, task 7496). The server makes it small, so the card shows what it keeps. */
export function PictureView({
  product,
  busy,
  error,
  onFile,
  onRemove,
}: {
  product: CatalogProduct;
  busy: boolean;
  error: string | null;
  onFile: (file: File) => void;
  onRemove: () => void;
}) {
  const picture = product.picture ?? null;
  const [asked, setAsked] = useState(false);
  // The id of the picture that did not load, so a new file gets a new try.
  const [lost, setLost] = useState<string | null>(null);
  // After a removal the button "Remove" is gone, so the focus goes to this part. A cancel gives it back to the button.
  const part = useRef<HTMLDivElement>(null);
  const focusAfter = useRef<HTMLDivElement | null>(null);
  return (
    <Card
      title={`Picture of ${product.name}`}
      note="One PNG or JPEG, 5 MB at most. We keep a small copy of it."
      action={
        <div className="flex flex-wrap items-center justify-end gap-2">
          <FileButton label={picture ? "Replace" : "Add a picture"} busy={busy} accept="image/png,image/jpeg" onFile={onFile} />
          {picture && (
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                focusAfter.current = null;
                setAsked(true);
              }}
            >
              Remove
            </Button>
          )}
        </div>
      }
    >
      {error && (
        <p className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
        </p>
      )}
      <div ref={part} tabIndex={-1} className="rounded outline-none focus-visible:ring-2 focus-visible:ring-ring">
        {picture ? (
          <div className="flex flex-wrap items-center gap-3 px-4 py-3">
            {lost === picture.id ? (
              <span className="basis-full text-xs text-destructive" role="alert">
                This picture did not load. Somebody can have changed it. Open the page again.
              </span>
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                key={picture.id}
                alt={`Picture of ${product.name}`}
                src={pr.pictureSrc(product.id, picture)}
                onError={() => setLost(picture.id)}
                className="h-24 w-24 shrink-0 rounded-lg border border-border bg-white object-contain p-1"
              />
            )}
            <span className="min-w-0 text-xs text-muted-foreground [overflow-wrap:anywhere]">{picture.name}</span>
          </div>
        ) : (
          <p className="px-4 py-3 text-xs text-muted-foreground">This product has no picture.</p>
        )}
      </div>
      <ConfirmDialog
        open={asked}
        title="Remove this picture?"
        subject={product.name}
        body="Everybody in your company loses it. This cannot be undone."
        confirmLabel="Remove picture"
        icon="Trash2"
        finalFocus={focusAfter}
        onConfirm={() => {
          focusAfter.current = part.current;
          setAsked(false);
          onRemove();
        }}
        onCancel={() => setAsked(false)}
      />
    </Card>
  );
}

function ImportPart({ busy, onFile, done, problems }: { busy: boolean; onFile: (f: File) => void; done: string | null; problems: PriceProblem[] }) {
  return (
    <Card
      title="Import a price list"
      note="One Excel or CSV file, with a column of SKU and of price. Currency, Starts and Ends are optional. With no currency, the price is in INR. With no start day, it starts today. One bad row stops the whole file, and nothing is added."
      action={<FileButton label="Choose a file" busy={busy} accept={pr.PRICE_FILE_TYPES} onFile={onFile} />}
      stack
    >
      {done && (
        <p className="px-4 py-3 text-xs text-foreground" role="status">
          {done}
        </p>
      )}
      {problems.length > 0 && (
        <ul className="divide-y divide-border/60" aria-label="The rows with a problem">
          {problems.map((p) => (
            <li key={p.row} className="flex flex-wrap gap-x-2 px-4 py-2 text-xs">
              <span className="text-muted-foreground">Row {p.row}</span>
              <span className="min-w-0 break-words text-foreground">{p.reason}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** *gst*: the member may set the GST fields and the picture (`quotes` of `GET /crm/mode`). */
export default function ProductsScreen({ gst = false }: { gst?: boolean }) {
  const [page, setPage] = useState<CatalogPage | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [asked, setAsked] = useState({ query: "", offset: 0 });
  const [product, setProduct] = useState<CatalogProduct | null>(null);
  const [prices, setPrices] = useState<Price[] | null>(null);
  const [today, setToday] = useState("");
  const [draft, setDraft] = useState<PriceDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tax, setTax] = useState<pr.TaxDraft | null>(null);
  const [taxError, setTaxError] = useState<string | null>(null);
  const [pictureError, setPictureError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [problems, setProblems] = useState<PriceProblem[]>([]);

  // Each state change is in a callback of the read, so no effect sets state at once.
  const readProducts = useCallback(() => {
    pr.listCatalog(asked.query, asked.offset)
      .then((got) => {
        setReadError(null);
        setPage(got);
        setProduct((now) => now ?? got.products[0] ?? null);
      })
      .catch((exc) => setReadError(failureWords(exc, TRY_AGAIN)));
  }, [asked]);

  const readPrices = useCallback((id: string) => {
    pr.listPrices(id)
      .then((got) => {
        setPrices(got.prices);
        setToday(got.today);
      })
      .catch((exc) => setError(failureWords(exc, TRY_AGAIN)));
  }, []);

  useEffect(readProducts, [readProducts]);
  const picked = product?.id ?? null;
  useEffect(() => {
    if (picked) readPrices(picked);
  }, [picked, readPrices]);

  const products = page?.products ?? null;
  const shown = products?.length ?? 0;
  const count = page ? pr.catalogCountText(page, shown) : "";
  const hasNext = page ? pr.catalogHasNext(page, shown) : false;
  const go = (query: string, offset: number) => {
    setPage(null);
    setAsked({ query: query.trim(), offset: Math.max(0, offset) });
  };

  const save = async () => {
    if (!draft || !product) return;
    setBusy(true);
    setError(null);
    try {
      if (draft.id && draft.updated_at) {
        await pr.changePrice(draft.id, {
          updated_at: draft.updated_at,
          amount: draft.amount.trim(),
          currency: draft.currency,
          valid_from: draft.valid_from,
          valid_to: draft.valid_to || null,
        });
      } else {
        await pr.addPrice({
          product_id: product.id,
          amount: draft.amount.trim(),
          currency: draft.currency,
          valid_from: draft.valid_from,
          valid_to: draft.valid_to || null,
        });
      }
      setDraft(null);
    } catch (exc) {
      setError(failureWords(exc, TRY_AGAIN));
    } finally {
      setBusy(false);
      readPrices(product.id);
    }
  };

  /** Put *got* in the list, and in the open product while it is still the open one. */
  const keepProduct = (got: CatalogProduct) => {
    // The answer of a change names no picture, so the product keeps the one that it has.
    const merged = (had: CatalogProduct) => ({ ...got, picture: had.picture });
    setPage((now) => now && { ...now, products: now.products.map((p) => (p.id === got.id ? merged(p) : p)) });
    setProduct((now) => (now?.id === got.id ? merged(now) : now));
  };

  const saveTax = async () => {
    if (!tax) return;
    setBusy(true);
    setTaxError(null);
    try {
      keepProduct(await pr.changeTax(tax));
      setTax(null);
    } catch (exc) {
      setTaxError(failureWords(exc, TRY_AGAIN));
      // ⚠️ Only this 409 renews the version. After each other fault the next save sends the old
      // one, so a change of somebody else is never replaced with no word.
      const now = pr.productOfNow(exc);
      if (now) {
        keepProduct(now);
        const next = pr.rebaseTax(tax, now);
        // Nothing is left to save: the product has the typed values already. So the form closes.
        const same = Object.keys(pr.taxChanges(next)).length === 0;
        setTax(same ? null : next);
        if (same) setTaxError(null);
      }
    } finally {
      setBusy(false);
    }
  };

  /** Change the picture of the open product with *work*. */
  const changePicture = async (work: (id: string) => Promise<pr.ProductPicture | null>) => {
    if (!product) return;
    setBusy(true);
    setPictureError(null);
    try {
      const { id } = product;
      const picture = await work(id);
      // Only the picture: a read can bring new values of the product while the file goes up.
      const merged = (p: CatalogProduct) => (p.id === id ? { ...p, picture } : p);
      setPage((now) => now && { ...now, products: now.products.map(merged) });
      setProduct((now) => now && merged(now));
    } catch (exc) {
      setPictureError(failureWords(exc, TRY_AGAIN));
    } finally {
      setBusy(false);
    }
  };

  const addPicture = (file: File) => {
    const issue = pictureIssue(file);
    if (issue) setPictureError(issue);
    else void changePicture((id) => pr.setPicture(id, file));
  };

  const upload = async (file: File) => {
    setBusy(true);
    setDone(null);
    setProblems([]);
    setError(null);
    try {
      const got = await pr.importPrices(file);
      setDone(pr.addedText(got.added));
    } catch (exc) {
      setDone(failureWords(exc, TRY_AGAIN));
      if (exc instanceof CrmError) setProblems(pr.problemsOf(exc.detail));
    } finally {
      setBusy(false);
      if (picked) readPrices(picked);
    }
  };

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <Card title="Products" note="Pick a product to read and change its prices.">
        <form
          role="search"
          className="flex flex-wrap items-center gap-2 px-4 pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            go(search, 0);
          }}
        >
          <Input
            inputSize="sm"
            className="w-full sm:w-64"
            value={search}
            maxLength={64}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by SKU"
            aria-label="Search products by SKU"
          />
          <Button size="sm" variant="secondary" type="submit">
            Search
          </Button>
          {asked.query && (
            <Button
              size="sm"
              variant="ghost"
              type="button"
              onClick={() => {
                setSearch("");
                go("", 0);
              }}
            >
              Clear
            </Button>
          )}
        </form>
        {readError ? (
          <div className={STATE_ROW} role="alert">
            <span className="text-destructive">{readError}</span>
            <Button size="sm" variant="secondary" onClick={readProducts}>
              Retry
            </Button>
          </div>
        ) : products === null ? (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        ) : products.length === 0 ? (
          <p className="px-4 py-3 text-xs text-muted-foreground">
            {asked.query ? "No product has that text in its SKU." : "No products yet."}
          </p>
        ) : (
          <>
            <ul className="flex flex-wrap gap-2 px-4 py-3" aria-label="Products">
              {products.map((p) => (
                <li key={p.id} className="min-w-0 max-w-full">
                  <Button
                    size="sm"
                    className="max-w-full"
                    variant={p.id === picked ? "primary" : "secondary"}
                    aria-pressed={p.id === picked}
                    disabled={busy}
                    title={`${p.sku} · ${p.name}`}
                    onClick={() => {
                      setDraft(null);
                      setError(null);
                      setTax(null);
                      setTaxError(null);
                      setPictureError(null);
                      if (p.id !== picked) setPrices(null);
                      setProduct(p);
                    }}
                  >
                    <span className="truncate">
                      {p.sku} · {p.name}
                    </span>
                  </Button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center gap-2 px-4 pb-3 text-xs text-muted-foreground">
              <span aria-live="polite">{count}</span>
              {(asked.offset > 0 || hasNext) && (
                <span className="ml-auto flex gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={asked.offset === 0}
                    onClick={() => go(asked.query, asked.offset - pr.CATALOG_PAGE)}
                  >
                    Previous
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!hasNext}
                    onClick={() => go(asked.query, asked.offset + pr.CATALOG_PAGE)}
                  >
                    Next
                  </Button>
                </span>
              )}
            </div>
          </>
        )}
      </Card>
      {product && gst && (
        <TaxView
          product={product}
          draft={tax}
          busy={busy}
          error={taxError}
          onDraft={(d) => {
            if (d === null) setTaxError(null);
            setTax(d);
          }}
          onSave={() => void saveTax()}
        />
      )}
      {product && gst && (
        <PictureView
          key={product.id}
          product={product}
          busy={busy}
          error={pictureError}
          onFile={addPicture}
          onRemove={() => void changePicture(pr.removePicture)}
        />
      )}
      {product && (
        <PricesView
          product={product}
          prices={prices}
          today={today}
          draft={draft}
          busy={busy}
          error={error}
          onEdit={(d) => {
            setError(null);
            setDraft(d);
          }}
          onDraft={setDraft}
          onSave={() => void save()}
          onCancel={() => setDraft(null)}
        />
      )}
      <ImportPart busy={busy} onFile={(f) => void upload(f)} done={done} problems={problems} />
    </div>
  );
}
