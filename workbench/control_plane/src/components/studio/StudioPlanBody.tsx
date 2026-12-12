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
import CollapsibleSection from "@/components/ui/Collapsible";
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

const More = ({ n }: { n: number }) => (n > 0 ? <li className="text-[11px] text-muted-foreground">and {n} more</li> : null);

export function StudioPlanBody({ plan, detailsOpen }: { plan: PlanCard; detailsOpen?: boolean }) {
  if (plan.first) return <FirstPlanBody plan={plan} detailsOpen={detailsOpen} />;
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

// ---------------------------------------------------------------- code-first --

/** The words after the first `n` names of a list: "A, B and 2 more". */
function names(list: string[], more: number, shown = 3): string {
  const head = list.slice(0, shown);
  const rest = list.length - head.length + more;
  const joined = head.length > 1 ? `${head.slice(0, -1).join(", ")}${rest > 0 ? "," : " and"} ${head[head.length - 1]}` : head[0] ?? "";
  return rest > 0 ? `${joined} and ${rest} more` : joined;
}

/** One row of the closed card: a small muted label and the bigger content. */
function Row({ id, label, children, tone }: { id: string; label: string; children: ReactNode; tone?: string }) {
  return (
    <div data-plan-row={id} className="flex min-w-0 gap-2">
      <dt className="w-[4.5rem] shrink-0 pt-px text-[11px] text-muted-foreground">{label}</dt>
      <dd className={`min-w-0 flex-1 break-words text-sm ${tone ?? "text-foreground"}`}>{children}</dd>
    </div>
  );
}

/**
 * The plan card of an org on `STUDIO_CODE_FIRST_ORGS` (STU-PLAN-CARD, task 5554). A member reads it in five
 * seconds: the purpose, then one row for each of the screens, the data, the connections and the audience.
 * What a member must not miss stays in view when the card is closed: a connection, a workflow that runs on
 * its own, a skill, custom code that runs on a server, and each note with a warning. `Details` holds the
 * rest, in plain words. The buttons and the line under them belong to `ConfirmationCard`.
 */
function FirstPlanBody({ plan, detailsOpen }: { plan: PlanCard; detailsOpen?: boolean }) {
  const screens = plan.screens.map((s) => s.name);
  const keeps = plan.data.map((d) => d.name);
  // A custom screen is the normal case here. Code of another kind runs on a server, so it stays in view.
  const serverCode = plan.custom.filter((c) => c.kind !== "screen");
  const hasDetails = plan.screens.length + plan.data.length + plan.actions.length + plan.custom.length
    + plan.readyMade.length + plan.files.length + plan.views.length > 0;
  return (
    <div data-plan-card="" data-plan-first="" className="min-w-0 space-y-2 text-foreground">
      {plan.purpose && <p data-plan-purpose="" className="line-clamp-2 break-words text-sm">{plan.purpose}</p>}
      <dl className="space-y-1">
        {screens.length > 0 && (
          <Row id="screens" label={screens.length + plan.screensMore > 1 ? "Screens" : "Screen"}>{names(screens, plan.screensMore)}</Row>
        )}
        {keeps.length > 0 && <Row id="data" label="Keeps">{names(keeps, plan.dataMore)}</Row>}
        {plan.connections.length > 0 && <Row id="connections" label="Connects">{names(plan.connections, plan.connectionsMore, 5)}</Row>}
        {plan.workflows.length > 0 && <Row id="workflows" label="Runs alone">{names(plan.workflows, plan.workflowsMore)}</Row>}
        {plan.skill && <Row id="skill" label="Chat">{plan.skill}</Row>}
        {serverCode.length > 0 && (
          <Row id="server-code" label="Code">{serverCode.map((c) => c.need || `A custom ${c.kind}`).join(", ")}</Row>
        )}
        {plan.runtime && <Row id="runtime" label="Server">{plan.runtime}</Row>}
        {plan.audience && <Row id="audience" label="For">{plan.audience}</Row>}
      </dl>
      {plan.notes.map((n, i) => <p key={i} className="break-words text-xs text-warning" data-plan-note="">{n}</p>)}
      {hasDetails && (
        <CollapsibleSection label="Details" defaultOpen={detailsOpen ?? false} className="min-w-0" ariaLabel="Details of the plan">
          <div data-plan-details="" className="min-w-0 space-y-2 text-xs">
            {plan.screens.length > 0 && (
              <Section id="screens" title="Screens">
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
                  <p className="break-words text-muted-foreground">
                    Views: {plan.views.join(", ")}{plan.viewsMore > 0 ? `, and ${plan.viewsMore} more` : ""}
                  </p>
                )}
              </Section>
            )}
            {plan.data.length > 0 && (
              <Section id="data" title="What it keeps">
                <ul className="space-y-0.5">
                  {plan.data.map((d, i) => (
                    <li key={i} className="break-words">
                      <span className="font-medium">{d.name}</span>
                      {d.fields.length > 0 && (
                        <span className="text-muted-foreground">{`: ${d.fields.join(", ")}${d.more > 0 ? `, and ${d.more} more` : ""}`}</span>
                      )}
                    </li>
                  ))}
                  <More n={plan.dataMore} />
                </ul>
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
            {(plan.custom.length > 0 || plan.customMore > 0 || plan.readyMade.length > 0 || plan.files.length > 0) && (
              <Section id="custom" title="Made for this app">
                <ul className="space-y-1">
                  {plan.custom.map((c, i) => (
                    <li key={i} className="break-words">
                      <span className="font-medium">{c.need || `A custom ${c.kind}`}</span>
                      {c.gap && <p className="text-muted-foreground">Why: {c.gap}</p>}
                    </li>
                  ))}
                  <More n={plan.customMore} />
                  {plan.readyMade.length > 0 && (
                    <li className="break-words text-muted-foreground">Ready-made: {plan.readyMade.join(", ")}</li>
                  )}
                  {plan.files.length > 0 && (
                    <li className="break-words text-muted-foreground">
                      {plural(plan.files.length, "code file")}: {plan.files.map((f) => f.path).join(", ")}
                    </li>
                  )}
                </ul>
              </Section>
            )}
          </div>
        </CollapsibleSection>
      )}
      <p data-plan-approve="" className="break-words text-xs text-muted-foreground">
        Nothing goes live yet. You see it first, and then you publish it.
      </p>
    </div>
  );
}
