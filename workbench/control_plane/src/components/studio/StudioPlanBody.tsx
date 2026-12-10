"use client";

/**
 * The body of the plan card of a Studio build (STU-CF-R2, owner 2026-12-07: "The text in the card
 * doesn't seem to be formatted properly"). It draws the sections of `PlanCard`: the app, the
 * screens, the data, what it can do, the connections, who it is for, and the custom code with each
 * gap in full. Then one line on what Approve does. The buttons belong to `ConfirmationCard`.
 *
 * No « » mark and no id reaches it: `planFromEvent` strips them, and the server sends words.
 * Fence: `StudioPlanBody.test.tsx`.
 */

import type { ReactNode } from "react";

import AppIcon from "@/components/Icon";
import type { PlanCard } from "@/lib/studio/planCard";
import { plural } from "@/lib/studio/studioSteps";

/** One section of a Studio card: a small heading over its rows. `StudioPublishBody` draws it too. */
export function Section({ title, children, id }: { title: string; children: ReactNode; id: string }) {
  return (
    <section data-plan-section={id} className="min-w-0">
      <h4 className="mb-0.5 text-[11px] font-medium text-muted-foreground">{title}</h4>
      {children}
    </section>
  );
}

export const More = ({ n }: { n: number }) => (n > 0 ? <li className="text-[11px] text-muted-foreground">and {n} more</li> : null);

export function StudioPlanBody({ plan }: { plan: PlanCard }) {
  return (
    <div data-plan-card="" className="min-w-0 space-y-2.5 text-xs text-foreground">
      <div className="flex min-w-0 items-center gap-2">
        <span className="grid size-7 shrink-0 place-items-center rounded-md bg-secondary text-muted-foreground">
          <AppIcon name={plan.icon ?? "Boxes"} size={16} />
        </span>
        <div className="min-w-0">
          <p data-plan-name="" className="break-words text-sm font-medium leading-tight">{plan.name}</p>
          {plan.purpose && <p className="break-words text-[11px] text-muted-foreground">{plan.purpose}</p>}
        </div>
      </div>

      {plan.screens.length > 0 && (
        <Section id="screens" title={`Screens (${plan.screens.length + plan.screensMore})`}>
          <ul className="space-y-0.5">
            {plan.screens.map((s, i) => (
              <li key={i} className="break-words">
                <span className="font-medium">{s.name}</span>
                {s.line && <span className="text-muted-foreground"> · {s.line}</span>}
              </li>
            ))}
            <More n={plan.screensMore} />
          </ul>
          {plan.views.length > 0 && (
            <p data-plan-views="" className="break-words text-[11px] text-muted-foreground">
              Views: {plan.views.join(", ")}{plan.viewsMore > 0 ? `, and ${plan.viewsMore} more` : ""}
            </p>
          )}
          {plan.nav && <p data-plan-nav="" className="break-words text-[11px] text-muted-foreground">Menu: {plan.nav}</p>}
        </Section>
      )}

      {plan.data.length > 0 && (
        <Section id="data" title="Data it keeps">
          <ul className="space-y-1">
            {plan.data.map((d, i) => (
              <li key={i} className="break-words">
                <span className="font-medium">{d.name}</span>
                <span className="text-muted-foreground">
                  {d.fields.length > 0 ? `: ${d.fields.join(", ")}${d.more > 0 ? `, and ${d.more} more` : ""}` : " has no fields yet"}
                </span>
              </li>
            ))}
            <More n={plan.dataMore} />
          </ul>
          {plan.tables && <p data-plan-tables="" className="break-words text-[11px] text-muted-foreground">{plan.tables}</p>}
        </Section>
      )}

      {plan.actions.length > 0 && (
        <Section id="actions" title="What it can do">
          <ul className="list-inside list-disc space-y-0.5 marker:text-muted-foreground">
            {plan.actions.map((a, i) => <li key={i} className="break-words">{a}</li>)}
            <More n={plan.actionsMore} />
          </ul>
        </Section>
      )}

      {plan.workflows.length > 0 && (
        <Section id="workflows" title="Workflows">
          <ul className="list-inside list-disc space-y-0.5 marker:text-muted-foreground">
            {plan.workflows.map((w, i) => <li key={i} className="break-words">{w}</li>)}
            <More n={plan.workflowsMore} />
          </ul>
        </Section>
      )}

      {plan.skill && (
        <Section id="skill" title="Skill">
          <p className="break-words">{plan.skill}</p>
        </Section>
      )}

      {plan.connections.length > 0 && (
        <Section id="connections" title="Connections">
          <p className="break-words">{plan.connections.join(", ")}{plan.connectionsMore > 0 ? `, and ${plan.connectionsMore} more` : ""}</p>
        </Section>
      )}

      {plan.audience && (
        <Section id="audience" title="Who it is for">
          <p className="break-words">{plan.audience}</p>
        </Section>
      )}

      {(plan.custom.length > 0 || plan.customMore > 0 || plan.readyMade.length > 0 || plan.files.length > 0) && (
        <Section id="custom" title="Custom code">
          <ul className="space-y-1.5">
            {plan.custom.map((c, i) => (
              <li key={i} className="break-words">
                <span className="font-medium">{c.need || `A custom ${c.kind}`}</span>
                <span className="text-muted-foreground"> ({c.kind})</span>
                {c.gap && <p className="text-[11px] text-muted-foreground">Why: {c.gap}</p>}
              </li>
            ))}
            <More n={plan.customMore} />
            {plan.readyMade.length > 0 && (
              <li className="break-words text-muted-foreground">Ready-made parts: {plan.readyMade.join(", ")}</li>
            )}
            {plan.files.length > 0 && (
              <li className="break-words">
                <span className="text-muted-foreground">{plural(plan.files.length, "code file")} that publish with the app: </span>
                {plan.files.map((f) => `${f.path} (${plural(f.lines, "line")})`).join(", ")}
                {plan.filesSummary && (
                  <span data-plan-files-hash="" className="text-muted-foreground">
                    {` · ${plural(plan.filesSummary.lines, "line")} in all, hash ${plan.filesSummary.hash}`}
                  </span>
                )}
              </li>
            )}
          </ul>
        </Section>
      )}

      {plan.notes.map((n, i) => <p key={i} className="break-words text-[11px] text-warning" data-plan-note="">{n}</p>)}
      <p className="break-words text-[11px] text-muted-foreground">
        {[plan.parts > 0 ? `${plural(plan.parts, "part")}.` : "", plan.runtime, plan.cost].filter(Boolean).join(" ")}
      </p>
      {plan.approve && (
        <p data-plan-approve="" className="break-words rounded-md border border-border bg-secondary/40 px-2 py-1.5 text-xs">
          {plan.approve} Reject builds nothing. To change the plan, tell me in the chat.
        </p>
      )}
    </div>
  );
}
