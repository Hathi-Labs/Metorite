"use client";

// Tiers and their backups — what a customer picks, and what happens when it
// stops answering.
//
// 🔴 **This page exists because `/models` was doing two jobs.** The catalog and
// the tier bindings sat on one screen, so a reader had to know which of two
// questions they were answering before they could read anything. Finding a
// model is one job. Deciding what a tier runs on is another.
//
// ⚠️ Every judgement is imported from `@/lib/fallback`, never written inline.
// This app's suite carries no React renderer, so logic in JSX is untested by
// construction and `fallback.test.ts` is the fence.
//
// ⚠️ **THIS COMMENT WAS STALE AND SAID THE OPPOSITE OF THE TRUTH.** It read
// "a backup step cannot be SAVED yet — `tier_binding` holds one model per
// (tier, job) with no ordering column". Migration 011 added `rank`: it is
// `NOT NULL DEFAULT 1`, it sits inside the primary key, and a
// `CHECK (rank >= 1)` guards it. Chains of any length have been storable for
// many migrations, and this board's own ↑/↓ controls already save them.
//
// 🔴 **A stale comment is worse than no comment.** Somebody reading this file
// to decide whether failover works would have concluded it does not, and then
// either built a second mechanism or told a customer we have none. Checked
// against the live schema on 2026-09-19.

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";

import { categoricalChip, providerGlyph } from "@/lib/categorical";
import type { AiCatalog, Tier, TierJob, TierRate } from "@/lib/contract";
import {
  type ChainContext,
  chainLabel,
  chainProblems,
  chainTone,
  orderedChain,
  outageHeadline,
  outageReport,
  tierNextStep,
  backupOptions,
  backupOptionLabel,
  vendorsByBlastRadius,
  OUTAGE_VENDOR_HEAD,
  unusedModels,
} from "@/lib/fallback";
import { HELP_TIERS } from "@/lib/help";
import { FORM } from "@/lib/words";
import { describeTierRate } from "@/lib/catalog";
import { capableModelsFor } from "@/lib/readiness";
import { chipClass, pricingTone } from "@/lib/tone";
import { DECIDE_TIER } from "@/lib/decide";
import { STT_TIER, VISION_TIER } from "@/lib/voiceTry";
import TryDecision from "./TryDecision";
import TrySpeech from "./TrySpeech";
import TryVision from "./TryVision";
import { plain } from "@/lib/plain";
import Plain from "@/app/Plain";

function Provider({ model }: { model: string }) {
  const p = model.includes("/") ? model.slice(0, model.indexOf("/")) : model;
  return (
    <span className={categoricalChip(p)} title={`Supplied by ${p}`}>
      <span className="glyph">{providerGlyph(p)}</span>
      {p}
    </span>
  );
}

const chainKey = (tier: string, task: string) => `${tier}::${task}`;

/** One job, and the chain the Router walks for it.
 *
 * 🔴 **A chain is edited locally and saved WHOLE.** The Console writes every
 * step at one `effective_from` (migration 011), so "remove a step" is "send
 * the chain you want" — there is no delete. Saving on every click would work
 * and would fill the audit trail with half-finished chains, so the draft
 * lives here until somebody means it.
 *
 * ⚠️ Module scope, never inside TierBoard: a component declared during
 * a render is a NEW type every render, so React remounts it on every
 * keystroke and focus dies. ProviderAdmin's header states the rule.
 */
function Job({
  tier, job, ctx, models, rateFor, taskLabel, drafts, setDrafts,
  adding, setAdding, pick, setPick, busy, saveChain, unbindJob,
}: {
  tier: Tier;
  job: TierJob;
  ctx: ChainContext;
  models: AiCatalog["models"];
  rateFor: Map<string, TierRate>;
  taskLabel: (slug: string) => string;
  drafts: Record<string, string[]>;
  setDrafts: (d: Record<string, string[]>) => void;
  adding: string | null;
  setAdding: (k: string | null) => void;
  pick: string;
  setPick: (p: string) => void;
  busy: boolean;
  saveChain: (tier: string, task: string, models: string[]) => void;
  unbindJob: (tier: string, task: string) => void;
}) {
  const saved = orderedChain(job).map((s) => s.model);
  const k = chainKey(tier.slug, job.task);
  const chain = drafts[k] ?? saved;
  // Element by element, with no separator at all. A joined comparison
  // needs a character that cannot appear in a model id, and picking one
  // is a bug waiting for the first id that contains it.
  const dirty =
    chain.length !== saved.length || chain.some((m, i) => m !== saved[i]);

  // ⚠️ Judged on the DRAFT, not on what is saved. An operator adding a
  // second Anthropic model should be told it is not a real backup before
  // they save it, not after.
  const shown: TierJob = { ...job, chain: chain.map((m, i) => ({ model: m, rank: i + 1 })) };
  const problems = chainProblems(shown, ctx);
  const tone = chainTone(problems);

  const options = capableModelsFor(
    models.flatMap((m) => m.kinds.map((kind) => ({ model: m.id, task: kind }))),
    job.task,
  ).filter((m) => !chain.includes(m));

  const setChain = (next: string[]) => setDrafts({ ...drafts, [k]: next });

  function move(from: number, to: number) {
    if (to < 0 || to >= chain.length) return;
    const next = [...chain];
    const [s] = next.splice(from, 1);
    next.splice(to, 0, s);
    setChain(next);
  }

  return (
    <div className="job">
      <div className="job-head">
        <span className="job-name">{taskLabel(job.task)}</span>
        {tier.task != null && job.task !== tier.task && (
          <span className={chipClass("warn")}
            title="An older binding: this tier is set up for a different job. It still serves. Move it to the right tier when you can.">
            wrong kind for this tier
          </span>
        )}
        <span className={chipClass(tone)}>{chainLabel(shown, problems)}</span>
        {(() => {
          // What this job BILLS (D67). "no price" warns because the job
          // answers customers and charges nothing - loudly, like the rail.
          const r = rateFor.get(k);
          if (!r || r.mode === "unpriced") {
            return (
              // The chip IS the link. "Set it on the Pricing page" with no
              // route means the reader has to know the nav by heart.
              <a
                className={chipClass("warn")}
                href="/pricing"
                title={HELP_TIERS.noPrice}
              >
                no price
              </a>
            );
          }
          return (
            <a
              className={chipClass(pricingTone(r.mode))}
              href="/pricing"
              title="What a customer pays for this tier and job. Opens the Pricing page, where the rate card is set."
            >
              {r.mode === "priced" ? describeTierRate(r) : r.mode}
            </a>
          );
        })()}
      </div>

      <ol className="chain">
        {chain.map((model, i) => (
          <li key={`${model}-${i}`}>
            <span className="rank" aria-hidden="true">{i + 1}</span>
            <div className="chainbody">
              <span className="job-model">{model}</span>
              <Provider model={model} />
            </div>
            <div className="stepactions">
              <button type="button" className="linklike" aria-label={`Move ${model} up`} title={HELP_TIERS.moveUp}
                disabled={i === 0} onClick={() => move(i, i - 1)}>↑</button>
              <button type="button" className="linklike" aria-label={`Move ${model} down`} title={HELP_TIERS.moveDown}
                disabled={i === chain.length - 1} onClick={() => move(i, i + 1)}>↓</button>
              <button type="button" className="linklike" aria-label={`Remove ${model}`} title={HELP_TIERS.remove}
                onClick={() => setChain(chain.filter((_, j) => j !== i))}>Remove</button>
            </div>
          </li>
        ))}
      </ol>

      {problems.length > 0 && (
        <ul className="problems">
          {problems.map((p) => (
            <li key={p.label}>
              <span className={chipClass(p.tone)}>{p.label}</span>
              <span className="muted small">{p.detail}</span>
            </li>
          ))}
        </ul>
      )}

      {adding === k ? (
        <div className="job-edit">
          <label htmlFor={`add-${k}`}>
            {chain.length === 0 ? "First choice" : "Try this next"}
          </label>
          {/* 🔴 **Grouped by provider, because the warning above tells the
              operator to add "a step from a different provider" and the old
              flat list made them read a prefix off forty-three strings to do
              it. A provider the chain does not use yet sorts FIRST — those are
              the choices that fix the warning.

              ⚠️ Each option carries what the model costs US. A backup is
              chosen under time pressure, and two models from one vendor can
              differ tenfold. An unpriced one says so rather than looking
              equal to a model whose margin is known. */}
          <select
            id={`add-${k}`}
            value={pick}
            title={HELP_TIERS.picker}
            onChange={(e) => setPick(e.target.value)}
          >
            <option value="">Choose a model…</option>
            {backupOptions(options, models, chain).map((g) => (
              <optgroup
                key={g.provider}
                label={
                  g.alreadyInChain
                    ? plain(`${g.provider} — already in this chain`)
                    : plain(`${g.provider} — a different provider`)
                }
              >
                {g.options.map((o) => (
                  <option key={o.model} value={o.model}>
                    {backupOptionLabel(o)}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          {options.length === 0 && (
            <p className="field-hint">
              Every model that can do this job is already in the list.{" "}
              <a href="/models">Add another on the Models page</a> first.
            </p>
          )}
          <div className="job-actions">
            <button type="button" disabled={!pick}
              title={pick ? HELP_TIERS.addStep : "Choose a model above first."}
              onClick={() => { setChain([...chain, pick]); setAdding(null); setPick(""); }}>
              {FORM.add}
            </button>
            {/* `secondary`, never `linklike`. A peer action in a paired row
                matches its partner's metrics and differs only in weight. */}
            <button type="button" className="secondary" onClick={() => setAdding(null)}>
              {FORM.cancel}
            </button>
          </div>
        </div>
      ) : (
        <button type="button" className="linklike add-job"
          onClick={() => { setAdding(k); setPick(""); }}>
          {chain.length === 0 ? "+ Choose a model" : "+ Add a backup"}
        </button>
      )}

      {dirty && (
        <>
          {/* 🔴 **The dead end this closes.** Owner report, 2026-09-22:
              "I do not see a way in which I can save my changes."

              An operator who empties a chain to rebuild it met a greyed-out
              Save with NO reason on it. Nothing on screen said the chain
              needed a model, so the button read as broken rather than as
              refusing. The refusal itself is right — saving an empty chain
              takes the tier off the air — so it stays, and now it speaks. */}
          {/* 📌 **This used to be a dead end, and the owner hit it.** H-178.
              The hint explained why Save was greyed out and offered no way
              forward, which is only half a fix: for `tier-stt` — a Groq model
              on a box with no Groq key — taking the job OFF the air was the
              right answer and the board could not express it. */}
          {chain.length === 0 && (
            <p className="field-hint">
              This job has no model left. Take it off the air, add a model
              below, or press {FORM.undo} to put back what was here.
            </p>
          )}
          <div className="job-actions">
            {chain.length === 0 ? (
              <button type="button" disabled={busy}
                className="danger"
                title={
                  "Write this job off the air. It will serve nothing and " +
                  "earn nothing until you bind a model again. The old " +
                  "binding is kept as history, not deleted."
                }
                onClick={() => unbindJob(tier.slug, job.task)}>
                {FORM.unbind}
              </button>
            ) : (
              <button type="button" disabled={busy}
                title={HELP_TIERS.saveOrder}
                onClick={() => saveChain(tier.slug, job.task, chain)}>
                {FORM.saveOrder}
              </button>
            )}
            <button type="button" className="secondary"
              title="Put back the saved order and lose these changes."
              onClick={() => { const d = { ...drafts }; delete d[k]; setDrafts(d); }}>
              {FORM.undo}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

export default function TierBoard({
  catalog,
  armed,
}: {
  catalog: AiCatalog;
  armed: string[];
}) {
  const { tiers, tasks, models, tierRates } = catalog;
  const ctx: ChainContext = useMemo(() => ({ models, armed }), [models, armed]);

  const [down, setDown] = useState<string[]>([]);
  // The chain being edited, per (tier, job). Absent means "as saved".
  const [drafts, setDrafts] = useState<Record<string, string[]>>({});
  const [adding, setAdding] = useState<string | null>(null);
  const [pick, setPick] = useState("");

  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  const step = tierNextStep(tiers, ctx);
  const spare = useMemo(() => unusedModels(tiers, models), [tiers, models]);
  const outcomes = useMemo(() => outageReport(tiers, down, ctx), [tiers, down, ctx]);
  const headline = outageHeadline(down, outcomes);

  // Every provider we could lose — the ones a chain actually names, not every
  // vendor in the world.
  // 🔴 **Worst first, and capped.** Measured 2026-09-19: this drew 67
  // chips across ten rows, alphabetically, so the first thing a reader saw was
  // a ghost tier's vendor rather than the one serving every chat band. A
  // control that needs ten rows of options is a list, not a question.
  const ranked = useMemo(() => vendorsByBlastRadius(tiers), [tiers]);
  const inUse = useMemo(
    () => ranked.slice(0, OUTAGE_VENDOR_HEAD).map((r) => r.provider),
    [ranked],
  );
  // ⚠️ A vendor the reader already switched off stays on screen even if it
  // ranks below the cap. Hiding a selected control makes the result change
  // with no visible cause.
  const shownVendors = useMemo(
    () => [...new Set([...inUse, ...down])],
    [inUse, down],
  );

  const taskLabel = (slug: string) =>
    tasks.find((t) => t.slug === slug)?.label ?? slug;

  // What the customer PAYS for each (tier, job) - D67. Read-only here; the
  // pricing panel below the board owns the writes.
  const rateFor = useMemo(
    () => new Map(tierRates.map((r) => [`${r.tier}::${r.task}`, r])),
    [tierRates],
  );

  /** The tier's jobs. D68: a categorised tier has exactly its OWN kind of
   *  job, so an empty one synthesizes it — the chain editor appears with
   *  no "which job?" question, because the tier's name already answered
   *  it. Saved jobs always render, a mismatched legacy one included. */
  function jobsFor(t: Tier): TierJob[] {
    if (t.task && !t.jobs.some((j) => j.task === t.task)) {
      return [...t.jobs, { tier: t.slug, task: t.task, chain: [] }];
    }
    return t.jobs;
  }

  /** Save one chain, whole.
   *
   * ⚠️ **`models`, never `model`.** The Console writes every step at one
   * `effective_from`, and a request that sent only the primary would REPLACE
   * the chain with a one-step chain — silently removing the backups the
   * operator just added.
   */
  async function unbindJob(tier: string, task: string) {
    // 📌 H-178. A DELETE, not a POST with an empty list — a caller that forgot
    // `models` must never take a tier off the air by accident.
    //
    // ⚠️ The Console APPENDS a tombstone and deletes nothing, because a past
    // invoice was computed against the binding it supersedes. So this is
    // reversible: bind a model again and the job comes back.
    setBusy(true);
    setResult(null);
    try {
      const res = await fetch("/api/operator/catalog/bindings", {
        method: "DELETE",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ tier, task }),
      });
      const text = await res.text();
      setResult({
        ok: res.ok,
        text: res.ok ? "" : `The Console refused: ${text}`,
      });
      if (res.ok) {
        // Drop the draft: the server is now the truth, and an empty draft
        // left behind would redraw the "no model left" state for ever.
        const d = { ...drafts };
        delete d[chainKey(tier, task)];
        setDrafts(d);
        router.refresh();
      }
    } catch {
      setResult({
        ok: false,
        text:
          plain("The Console did not answer. The job was NOT taken off the air — " +
          "check the network and try again."),
      });
    } finally {
      setBusy(false);
    }
  }

  async function saveChain(tier: string, task: string, models: string[]) {
    setBusy(true);
    setResult(null);
    try {
      const res = await fetch("/api/operator/catalog/bindings", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ tier, task, models }),
      });
      const text = await res.text();
      setResult({ ok: res.ok, text: res.ok ? "" : `The Console refused: ${text}` });
      // ⚠️ Keep the draft: it IS the state just saved. Deleting it here
      // rolled the board back to the stale server props, so a saved backup
      // vanished and read as a failed save. refresh() re-reads the props,
      // and once they land the draft and the truth agree.
      if (res.ok) router.refresh();
    } catch {
      setResult({
        ok: false,
        text: plain("The Console did not answer. The chain did not save — check the network and try again."),
      });
    } finally {
      setBusy(false);
    }
  }


  return (
    <>
      <div className={`nextstep ${step.tone}`}>
        <span className="dot" aria-hidden="true" />
        <div>
          <h2>{step.title}</h2>
          <p>{step.detail}</p>
        </div>
      </div>

      {result && (
        <p className={result.ok ? "result ok" : "result err"}>
          {result.ok
            ? "Saved. The old model stays on record, so an old invoice still shows what it charged."
            : result.text}
        </p>
      )}

      {/* ── The outage simulator ── */}
      <section className="panel">
        <div className="panel-head">
          <h2>What if a provider goes down?</h2>
          <p><Plain>
            Turn one off and see what our customers would lose. Nothing here
            changes anything — it is a question, not a switch.
          </Plain></p>
        </div>

        <div className="facetrow">
          {inUse.length === 0 ? (
            <span className="muted small">
              No tier points at anything yet, so there is nothing to lose.
            </span>
          ) : (
            shownVendors.map((p) => (
              <button
                key={p}
                type="button"
                className="facet"
                title={HELP_TIERS.outageChip}
                aria-pressed={down.includes(p)}
                onClick={() =>
                  setDown(down.includes(p) ? down.filter((x) => x !== p) : [...down, p])
                }
              >
                <span className="glyph">{providerGlyph(p)}</span>
                {p}
              </button>
            ))
          )}
          {ranked.length > shownVendors.length && (
            <span className="muted small" title={HELP_TIERS.outageMore}>
              and {ranked.length - shownVendors.length} more, each serving fewer
              jobs than these
            </span>
          )}
        </div>

        <p className={`outage-line ${headline.tone}`}>{headline.text}</p>

        {down.length > 0 && (
          <ul className="outcomes">
            {outcomes
              .filter((o) => o.status !== "unaffected")
              .map((o) => (
                <li key={`${o.tier}::${o.task}`} className={o.status}>
                  <span className="chip">{o.tier}</span>
                  <span className="muted small">{taskLabel(o.task)}</span>
                  {o.status === "down" && (
                    <span className={chipClass("danger")}>stops completely</span>
                  )}
                  {o.status === "failover" && (
                    <span className={chipClass("warn")}>moves to {o.after}</span>
                  )}
                  {o.status === "already-broken" && (
                    <span className={chipClass("neutral")}><Plain>
                      already not working — not this outage
                    </Plain></span>
                  )}
                </li>
              ))}
          </ul>
        )}
      </section>

      {/* ── The tiers themselves ── */}
      {tiers.length === 0 ? (
        <div className="empty">
          <h2>No tiers yet</h2>
          <p className="muted"><Plain>
            A tier is a speed and quality setting a customer picks — Fast,
            Balanced or Powerful. Until one points at a model, every AI request
            fails.
          </Plain></p>
        </div>
      ) : (
        // D68: the board is organised by what each tier IS. The chat bands
        // are quality settings of one job; every other capability has its
        // own tier; anything the registry cannot place comes last, flagged.
        [
          {
            key: "chat",
            title: plain("Chat — the quality bands"),
            lede: "Four settings of the same job. A customer picks one; the price and the models differ, the job does not.",
            rows: tiers.filter((t) => t.registered && t.task === "chat"),
          },
          {
            key: "caps",
            title: "One tier per capability",
            lede: plain("Each of these IS its job — bind models and price it, and the app reaches it by name."),
            rows: tiers.filter((t) => t.registered && t.task && t.task !== "chat"),
          },
          {
            key: "loose",
            // The only group that folds. See the render comment below.
            foldByDefault: true,
            title: "Outside the registry",
            lede: plain("Bindings that name a tier the registry does not know, or rows with no category. They serve — and they cannot be priced until registered."),
            rows: tiers.filter((t) => !t.registered || !t.task),
          },
        ]
          .filter((g) => g.rows.length > 0)
          .map((g) => (
            <section key={g.key} className="tiersection">
              {/* 🔴 **The anomaly section COLLAPSES; the product ones do not.**
                  Measured 2026-09-19: "Outside the registry" was 13221px of a
                  17435px page and carried 105 of its 116 cards, because a list
                  of things that should not exist has no natural bound. The two
                  sections that describe the product were 701px and 898px
                  together and read fine.

                  ⚠️ **Closed is not hidden.** The count sits in the summary,
                  so a reader learns there are 105 without scrolling past 105.

                  ⚠️ **ONE path, not two.** `open` comes from the group, so the
                  card markup below is written once. A second branch would be a
                  second place to change every time a card grows a field. */}
              <details className="tiersection-fold" open={!g.foldByDefault}>
                <summary title={HELP_TIERS.section}>
                  <h2>{g.title}</h2>
                  <span className="muted small">
                    {g.rows.length} tier{g.rows.length === 1 ? "" : "s"}
                  </span>
                </summary>
                <p className="sectionlede">{g.lede}</p>
              <div className="tier-grid">
                {g.rows.map((t) => {
                  const jobs = jobsFor(t);
                  return (
                    <section className="tier-card" key={t.slug}>
                      <header>
                        <h3>{t.label}</h3>
                        {t.task && (
                          <span className="chip">{taskLabel(t.task)}</span>
                        )}
                        {!t.registered && (
                          <span className={chipClass("warn")}
                            title="A binding names this tier but tier_catalog does not. It serves, and it cannot be priced until registered.">
                            not in the registry
                          </span>
                        )}
                        {t.registered && !t.customerVisible && (
                          <span className={chipClass("neutral")}
                            title="customer_visible is FALSE, so no customer picker offers this tier. The Router or the app selects it, and usage still records it.">
                            not in the picker
                          </span>
                        )}
                      </header>
                      {t.blurb && <p className="muted small">{t.blurb}</p>}
                      {jobs.length === 0 && (
                        <p className="muted small">
                          Nothing bound yet. This tier serves nothing and
                          sells nothing until it points at a model.
                        </p>
                      )}
                      {jobs.map((j) => (
                        <Job key={j.task} tier={t} job={j} ctx={ctx}
                          models={models} rateFor={rateFor}
                          taskLabel={taskLabel} drafts={drafts}
                          setDrafts={setDrafts} adding={adding}
                          setAdding={setAdding} pick={pick} setPick={setPick}
                          busy={busy} saveChain={saveChain}
                          unbindJob={unbindJob} />
                      ))}
                      {/* CP-13b: prove the decide binding before an app
                          depends on it. The one tier with a Try panel. */}
                      {t.slug === DECIDE_TIER && <TryDecision />}
                      {/* VOX-4: the same proof for speech and for images. */}
                      {t.slug === STT_TIER && <TrySpeech />}
                      {t.slug === VISION_TIER && <TryVision />}
                    </section>
                  );
                })}
              </div>
              </details>
            </section>
          ))
      )}

      {/* ⚠️ A `note`, not a banner. Nothing here is broken — it is capacity we
          are not selling, and drawing it at alarm weight is how a real alarm
          stops being read. */}
      {spare.length > 0 && (
        <p className="note">
          {spare.length} model{spare.length === 1 ? "" : "s"} can do work no
          tier uses: {spare.slice(0, 6).join(", ")}
          {spare.length > 6 ? `, and ${spare.length - 6} more` : ""}<Plain>. Nothing is
          broken — it is capacity we are not selling.
        </Plain></p>
      )}

      {/* ── What the chains actually DID (013, slice 12) ── */}
      <section className="panel">
        <div className="panel-head">
          <h2>Failovers, last 14 days</h2>
          <p>
            Days on which a backup answered instead of the first choice. This
            reads the meter itself, so every row is a customer request the
            primary did not serve.
          </p>
        </div>
        {catalog.failovers.length === 0 ? (
          <p className="muted"><Plain>
            None. The first choice answered everything — or nothing has run
            yet, which the usage page can tell apart.
          </Plain></p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <div className="tablewrap">
              {/* ⚠️ A wide table must scroll INSIDE its own box. Without this the
            table widens the document and the whole page scrolls
            sideways, which moves the nav and every other panel with
            it. Measured at 390px on 2026-09-20. */}
              <table>
                <thead>
                  <tr>
                    <th>Day</th>
                    <th>Tier</th>
                    <th>Job</th>
                    <th>Served by</th>
                    <th>Requests</th>
                  </tr>
                </thead>
                <tbody>
                  {catalog.failovers.map((f) => (
                    <tr key={`${f.day}/${f.tier}/${f.task}/${f.model}/${f.rank}`}>
                      <td>{f.day}</td>
                      <td>{f.tier}</td>
                      <td>{tasks.find((t) => t.slug === f.task)?.label ?? f.task}</td>
                      <td>
                        <span className="mono">{f.model}</span>{" "}
                        <span className="muted small">backup #{f.rank}</span>
                      </td>
                      <td>{f.requests}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <p className="note">
        Changing a model keeps the old one on record, so an old invoice still
        shows what it charged. You need an open elevation window to save.
      </p>
    </>
  );
}
