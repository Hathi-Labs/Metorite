// CRX-HELP (task 6300): each module says what it is for.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { EmptyState } from "@/components/EmptyState";

import ModuleHelpLine, { HelpLink } from "../components/ModuleHelpLine";
import {
  HELP_KINDS,
  TERM_IDS,
  glossary,
  helpNames,
  moduleHelp,
  termText,
  withArticle,
  singularOfPlural,
} from "./moduleHelp";
import { ownHelpOf } from "./modules";
import { knownEmpty } from "./useKnownEmpty";

const names = helpNames();
const renamed = helpNames({
  deals: { label: "Opportunities", singular_label: "Opportunity" },
  leads: { label: "Prospects", singular_label: "Prospect" },
});

describe("the words of each module kind", () => {
  it.each(HELP_KINDS)("%s has a purpose, a what-is-it, a question and terms", (kind) => {
    const help = moduleHelp(kind, names, kind === "module" ? { label: "Sites" } : null);
    expect(help.purpose.length).toBeGreaterThan(10);
    // The line is one line: no break, and short enough to fit one row of a laptop.
    expect(help.purpose).not.toContain("\n");
    expect(help.purpose.length).toBeLessThan(120);
    const sentences = help.what.split(/(?<=[.!?])\s+/).filter(Boolean);
    expect(sentences.length).toBeGreaterThanOrEqual(3);
    expect(sentences.length).toBeLessThanOrEqual(5);
    expect(help.question.endsWith("?")).toBe(true);
    // The empty state names a first step, and never repeats the line above it.
    expect(help.empty.length).toBeGreaterThan(10);
    expect(help.empty).not.toBe(help.purpose);
    expect(help.terms.length).toBeGreaterThan(0);
    expect(help.ask).toContain(help.question.replace(/\?$/, ""));
  });

  it("explains every term of the glossary, with one or two sentences", () => {
    const all = glossary(names);
    expect(all.map((t) => t.id)).toEqual([...TERM_IDS]);
    for (const term of all) {
      const n = term.text.split(/(?<=[.!?])\s+/).filter(Boolean).length;
      expect(n).toBeGreaterThanOrEqual(1);
      expect(n).toBeLessThanOrEqual(3);
    }
  });

  it("says in plain words how a lead becomes a deal", () => {
    expect(moduleHelp("leads", names).what).toContain("you convert it. That can create or link a contact, a company and a deal");
    expect(moduleHelp("deals", names).question).toBe("What is a deal?");
    expect(moduleHelp("leads", names).question).toBe("What is a lead?");
    expect(moduleHelp("deals", names).terms.map((t) => t.id)).toEqual(
      expect.arrayContaining(["pipeline", "stage", "win-chance", "weighted"]),
    );
  });
});

describe("the org's own names", () => {
  it("takes the renamed record types, singular and plural", () => {
    const deals = moduleHelp("deals", renamed);
    expect(deals.question).toBe("What is an opportunity?");
    expect(deals.noun).toBe("opportunity");
    expect(deals.purpose + deals.what + deals.empty).not.toMatch(/\bdeals?\b/i);
    expect(deals.what).toContain("opportunity");
    const leads = moduleHelp("leads", renamed);
    expect(leads.question).toBe("What is a prospect?");
    expect(leads.what).toContain("That can create or link a contact, a company and an opportunity");
    expect(termText("weighted", renamed)).toContain("opportunity");
    expect(termText("weighted", renamed)).not.toMatch(/\bdeal\b/);
  });

  it("builds the singular from a list name alone (singular_label null)", () => {
    const only = helpNames({ deals: { label: "Opportunities", singular_label: null } });
    expect(only.deals).toEqual({ plural: "Opportunities", singular: "Opportunity" });
    const help = moduleHelp("deals", only);
    expect(help.question).toBe("What is an opportunity?");
    expect(help.noun).toBe("opportunity");
    expect(help.question + help.what + help.empty).not.toContain("opportunities?");
    // A stored singular wins, and no label keeps the default.
    expect(helpNames({ deals: { label: "Sales", singular_label: "Sale" } }).deals.singular).toBe("Sale");
    expect(helpNames({ leads: { label: "Prospects" } }).leads.singular).toBe("Prospect");
    expect(singularOfPlural("Companies")).toBe("Company");
  });

  it("picks a or an by sound", () => {
    expect(withArticle("Unit")).toBe("a unit");
    expect(withArticle("User")).toBe("a user");
    expect(withArticle("Hour")).toBe("an hour");
    expect(withArticle("Opportunity")).toBe("an opportunity");
    expect(withArticle("Umbrella")).toBe("an umbrella");
  });

  it("gives Mirror its own words: no add, move, convert or form advice", () => {
    for (const kind of ["leads", "contacts", "organizations", "deals"] as const) {
      const native = moduleHelp(kind, names);
      const mirror = moduleHelp(kind, names, null, { mirror: true });
      const all = `${mirror.purpose} ${mirror.what} ${mirror.empty}`;
      expect(mirror.purpose).toContain("Zoho");
      expect(mirror.empty).toContain("Change them in Zoho, and they update here.");
      expect(all).not.toMatch(/\b(add|convert|qualify|move|web form)\b/i);
      expect(mirror.terms.map((t) => t.id)).not.toContain("convert");
      expect(mirror.terms.map((t) => t.id)).not.toContain("qualified");
      expect(native.empty).not.toBe(mirror.empty);
    }
    expect(moduleHelp("deals", names, null, { mirror: true }).empty).toBe(
      "Your deals come from your Zoho CRM. Change them in Zoho, and they update here.",
    );
    expect(moduleHelp("deals", names).empty).toContain("Add a deal");
  });

  it("fits the stage words to the module", () => {
    expect(termText("stage", names, "leads")).toContain("qualifying a lead");
    expect(termText("stage", names, "leads")).not.toContain("sale");
    expect(termText("stage", names, "module")).not.toMatch(/deal|sale/);
    expect(termText("stage", names, "deals")).toContain("sale");
    expect(moduleHelp("leads", names).terms.find((t) => t.id === "stage")?.text).toContain("qualifying");
  });

  it("uses the org's plural for leads in the stage words", () => {
    expect(termText("stage", renamed, "leads")).toContain("Prospects show it as their status.");
    expect(termText("stage", renamed, "leads")).not.toContain("Leads");
    expect(termText("stage", names, "leads")).toContain("Leads show it as their status.");
  });

  it("does not repeat the page subtitle, and holds on a phone", () => {
    const reports = moduleHelp("reports", names).purpose.toLowerCase();
    expect(reports).not.toContain("forecast, funnel");
    expect(moduleHelp("dashboard", names).what).not.toContain("on the left");
  });

  it("says convert can create or link", () => {
    expect(termText("convert", names)).toContain("can create or link");
  });

  it("falls back to the default names with no labels", () => {
    expect(names.deals).toEqual({ plural: "Deals", singular: "Deal" });
    expect(names.organizations.plural).toBe("Companies");
    expect(withArticle("Opportunity")).toBe("an opportunity");
  });

  it("gives a custom module its own description, or a line built from its name", () => {
    const withText = moduleHelp("module", names, {
      label: "Sites",
      singular: "Site",
      description: "Every site we survey, and where the survey stands.",
    });
    expect(withText.purpose).toBe("Every site we survey, and where the survey stands.");
    expect(withText.question).toBe("What is a site?");
    const without = moduleHelp("module", names, { label: "Sites", singular: "Site", description: null });
    expect(without.purpose).toBe("Your own list of sites, with stages.");
    expect(without.what).toContain("A site is one record");
    // A blank description counts as none.
    expect(moduleHelp("module", names, { label: "Sites", description: "   " }).purpose).toContain("sites");
    // No singular label: the plural loses its last s.
    expect(moduleHelp("module", names, { label: "Sites" }).question).toBe("What is a site?");
    expect(moduleHelp("module", names, { label: "Site surveys", singular: "Site surveys" }).question).toBe("What is a site survey?");
    expect(moduleHelp("module", names, { label: "Facilities", singular: "Facilities" }).question).toBe("What is a facility?");
  });

  it("reads the description of a module from the module list", () => {
    const modules = [
      { api_name: "Sites", label: "Sites", singular_label: "Site", count: 0, own: true, description: "Survey sites." },
    ];
    expect(ownHelpOf(modules, "Sites")).toEqual({ label: "Sites", singular: "Site", description: "Survey sites." });
    expect(ownHelpOf(modules, "Missing").description).toBeNull();
  });
});

describe("the line, the link and the empty state", () => {
  const deals = moduleHelp("deals", names);

  it("draws the purpose and the link under the view bar", () => {
    const html = renderToStaticMarkup(<ModuleHelpLine help={deals} />);
    expect(html).toContain(deals.purpose);
    expect(html).toContain("What is a deal?");
    expect(html).toContain('aria-haspopup="dialog"');
    // It wraps on a phone, and it is muted.
    expect(html).toContain("flex-wrap");
    expect(html).toContain("text-muted-foreground");
  });

  it("carries the add button and the link in an empty state", () => {
    const html = renderToStaticMarkup(
      <EmptyState icon="Search" message="No records yet." hint={deals.empty} action={{ label: "New deal", onClick: () => {} }}>
        <HelpLink help={deals} />
      </EmptyState>,
    );
    expect(html).toContain("No records yet.");
    expect(html).toContain(deals.empty);
    expect(html).toContain("New deal");
    expect(html).toContain("What is a deal?");
  });
});

describe("the empty-list line does not flip on a reload", () => {
  it("keeps the last known answer while a load runs", () => {
    // First load: no answer yet, so the line waits (hidden).
    expect(knownEmpty(true, false, null)).toBe(true);
    // A reload of an empty list stays empty, whatever the stale rows say.
    expect(knownEmpty(true, false, true)).toBe(true);
    // A reload of a list with records keeps the line.
    expect(knownEmpty(true, true, false)).toBe(false);
    // Loaded: the live answer rules.
    expect(knownEmpty(false, true, false)).toBe(true);
    expect(knownEmpty(false, false, true)).toBe(false);
  });

  it("is read through the hook in the page and in the module list", () => {
    const read = (rel: string) => readFileSync(join(__dirname, "..", rel), "utf8");
    expect(read("page.tsx")).toContain("useKnownEmpty(");
    expect(read("components/ModuleList.tsx")).toContain("useKnownEmpty(");
    expect(read("page.tsx")).not.toMatch(/const listIsEmpty =\s*!store\.loading/);
  });
});

describe("the wiring", () => {
  const read = (rel: string) => readFileSync(join(__dirname, "..", rel), "utf8");

  it("shows the line on each module page, and on the list, board and module empty states", () => {
    const page = read("page.tsx");
    expect(page).toMatch(/\{pageHelp && !listIsEmpty \? <ModuleHelpLine help=\{pageHelp\} \/> : null\}/);
    // Reports, Forms and the dashboard say what they are for too.
    expect(page).toMatch(/\{pageKindHelp \? <ModuleHelpLine help=\{pageKindHelp\} \/> : null\}/);
    expect(page).toContain('moduleHelp("reports", helpNameSet)');
    expect(page).toContain('moduleHelp("forms", helpNameSet)');
    expect(page).toContain('moduleHelp("dashboard", helpNameSet)');
    expect(page).toContain("help={pageHelp ?? undefined}");
    expect(page).toContain("help={ownModule && pageHelp ? pageHelp : undefined}");
    expect(page).toContain("names={helpNameSet}");
    expect(read("components/ModuleList.tsx")).toContain("<ModuleHelpLine help={help} />");
    expect(read("components/ModuleList.tsx")).toContain("{help && !listEmpty ?");
    expect(read("components/RecordList.tsx")).toContain("`New ${help.noun}`");
    expect(read("components/RecordList.tsx")).toContain("<HelpLink help={help} />");
    expect(read("components/KanbanBoard.tsx")).toContain("`New ${help.noun}`");
  });

  it("gives the page the real CRM mode, so Mirror gets its own words", () => {
    const page = read("page.tsx");
    expect(page).toContain('moduleHelp(filterEntity, helpNameSet, null, { mirror: ctx.mode === "mirror" })');
  });

  it("asks the assistant through the shell, and builds no rail of its own", () => {
    const line = read("components/ModuleHelpLine.tsx");
    expect(line).toContain('from "@/lib/shell/assistant"');
    expect(line).toMatch(/openAssistant\(\{ draft: help\.ask, fresh: true \}\)/);
    expect(line).toContain("Ask the assistant");
  });

  it("puts a tip on the title bar and on the column heads", () => {
    const page = read("page.tsx");
    expect(page).toContain('<InfoTip label="In the pipeline"');
    expect(page).toContain('<InfoTip label="Weighted"');
    // A phone leaves the two tips out of the subtitle, which truncates (they stay in the popover terms).
    expect(page).toContain('view.tab === "deals" && !isMobile');
    // The org's plural, never the literal "open deals".
    expect(page).not.toMatch(/\$\{totals\.count\} open deals/);
    const board = read("components/KanbanBoard.tsx");
    expect(board).toContain('<InfoTip label="Win chance and weighted"');
  });
});
