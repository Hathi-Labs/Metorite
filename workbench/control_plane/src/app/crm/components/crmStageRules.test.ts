// CRX 9d (task 6150): the rules of a stage, on the screen.
//
// Spec: project-docs/specs/crm_complete.md §15, slice 9d. The Needs picker of
// the stage editor, the move dialog that asks for each missing value, and the
// client rules of `lib/stageRules.ts`. Off `CRM_STAGE_RULES_ORGS`, each screen is
// the screen of before.
//
// The runner has no DOM. A component renders to a string, `Modal` renders its
// children inline here, and a wiring rule is a scan of the source.
import { readFileSync } from "node:fs";

import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/ui/Modal", () => ({
  default: (props: { title?: string; description?: string; children?: ReactNode }) =>
    createElement("div", { "data-modal": props.title }, props.description, props.children),
}));

import type { FieldDef } from "../lib/fields";
import { validateStatusDraft } from "../lib/settings";
import {
  needError,
  needMessage,
  needOptions,
  needsAnswered,
  needsOfRefusal,
  needsPayload,
  orderedNeeds,
  stageNeeds,
  type StageNeed,
} from "../lib/stageRules";
import { useCrmStore } from "../lib/store";
import type { Status } from "../lib/types";
import MoveModal from "./MoveModal";
import { NativeStageForm } from "./PipelineSettings";

const read = (rel: string) =>
  readFileSync(new URL(rel, import.meta.url), "utf-8").split("\r\n").join("\n");
const noop = async () => true;

const def = (key: string, label: string, type: string, over: Partial<FieldDef> = {}): FieldDef => ({
  key,
  label,
  type,
  options: null,
  position: 0,
  visible: true,
  source: "native",
  api_name: null,
  ...over,
});

const DEAL_DEFS: FieldDef[] = [
  def("budget", "Budget", "decimal", { position: 2 }),
  def("po_number", "PO number", "text", { position: 1 }),
  def("old_code", "Old code", "text", { retired: true }),
  def("Amount", "Amount", "currency", { is_system: true }),
];
const LEAD_DEFS: FieldDef[] = [def("visit", "Visit", "date")];

const PROPOSAL: Status = {
  id: "s2",
  name: "Proposal",
  color: "gray",
  position: 10,
  type: "ongoing",
  is_default: false,
  probability: 50,
  required_fields: ["amount", "custom.budget"],
  max_dwell_days: null,
  hidden: false,
};

// ── The client rules ────────────────────────────────────────────────────────

describe("the Needs options", () => {
  it("lists the fixed fields of the kind, then the live fields that the company made", () => {
    const deal = needOptions("deal", DEAL_DEFS);
    expect(deal.map((o) => o.key)).toEqual([
      "amount",
      "expected_close_date",
      "company_id",
      "owner_email",
      "custom.po_number",
      "custom.budget",
    ]);
    expect(deal.map((o) => o.label)).toContain("Expected close date");
    const lead = needOptions("lead", LEAD_DEFS);
    expect(lead.map((o) => o.label)).toEqual(["Email", "Phone", "Company", "Lead source", "Owner", "Visit"]);
  });

  it("keeps a held name of a retired field, so an admin can clear it", () => {
    const options = needOptions("deal", DEAL_DEFS, ["custom.old_code"]);
    expect(options.at(-1)).toEqual({ key: "custom.old_code", label: "Old code", own: true, gone: true });
  });

  it("stores the names in the order of the list, whatever the order of the clicks", () => {
    const options = needOptions("deal", DEAL_DEFS);
    expect(orderedNeeds(options, ["custom.budget", "amount"])).toEqual(["amount", "custom.budget"]);
  });
});

describe("what a move still needs", () => {
  it("reads a column off the record and a company field off its custom values", () => {
    const needs = stageNeeds({ amount: null, custom: {} }, PROPOSAL, "deal", DEAL_DEFS);
    expect(needs.map((n) => [n.key, n.label, n.input])).toEqual([
      ["amount", "Amount", "amount"],
      ["custom.budget", "Budget", "custom"],
    ]);
    // 0 is a value, as on the gateway.
    expect(stageNeeds({ amount: 0, custom: { budget: 5 } }, PROPOSAL, "deal", DEAL_DEFS)).toEqual([]);
  });

  it("asks nothing for a retired field, or for one whose definition did not load", () => {
    const target = { required_fields: ["custom.old_code", "custom.budget"] };
    expect(stageNeeds({ custom: {} }, target, "deal", DEAL_DEFS).map((n) => n.key)).toEqual(["custom.budget"]);
    expect(stageNeeds({ custom: {} }, target, "deal", null)).toEqual([]);
  });

  it("asks a lead for the lead fields of its status", () => {
    const needs = stageNeeds(
      { email: "", custom: {} },
      { required_fields: ["email", "custom.visit", "amount"] },
      "lead",
      LEAD_DEFS,
    );
    expect(needs.map((n) => n.label)).toEqual(["Email", "Visit"]);
  });

  it("reads the needs of a refused move, and no other refusal", () => {
    const detail = {
      code: "stage_needs_fields",
      message: "Proposal needs Amount and Budget before a deal can enter it.",
      fields: [
        { name: "Amount", key: "amount", type: "number" },
        { name: "Budget", key: "custom.budget", type: "decimal" },
      ],
    };
    const needs = needsOfRefusal(detail, "deal", DEAL_DEFS);
    expect(needs?.map((n) => [n.key, n.input])).toEqual([
      ["amount", "amount"],
      ["custom.budget", "custom"],
    ]);
    // With no definition, the words and the type of the refusal draw the input.
    const bare = needsOfRefusal(detail, "deal", null);
    expect(bare?.[1]).toMatchObject({ label: "Budget", input: "custom", def: { type: "decimal" } });
    expect(needsOfRefusal({ code: "stage_not_in_pipeline" }, "deal", DEAL_DEFS)).toBeNull();
    expect(needsOfRefusal(undefined, "deal", DEAL_DEFS)).toBeNull();
  });

  it("puts each column at the top and each company field in custom", () => {
    const needs = stageNeeds({ custom: {} }, PROPOSAL, "deal", DEAL_DEFS);
    expect(needsPayload(needs, { amount: " 400000 ", "custom.budget": 5000 })).toEqual({
      amount: 400000,
      custom: { budget: 5000 },
    });
  });

  it("judges an answer as the gateway would", () => {
    const [amount, budget] = stageNeeds({ custom: {} }, PROPOSAL, "deal", DEAL_DEFS) as [StageNeed, StageNeed];
    expect(needError(amount, "")).toBe("Give a value. This stage needs it.");
    expect(needError(amount, "abc")).toBe("Give a number.");
    expect(needError(amount, "12")).toBeNull();
    expect(needError(budget, null)).toBe("Give a value. This field is required.");
    expect(needError(budget, 12.5)).toBeNull();
    expect(needsAnswered([amount, budget], { amount: "12" })).toBe(false);
    expect(needsAnswered([amount, budget], { amount: "12", "custom.budget": 3 })).toBe(true);
  });

  it("says nothing under an empty answer, and names the next step under a bad one", () => {
    const [amount, budget] = stageNeeds({ custom: {} }, PROPOSAL, "deal", DEAL_DEFS) as [StageNeed, StageNeed];
    expect(needMessage(budget, null)).toBeNull();
    expect(needMessage(amount, "  ")).toBeNull();
    expect(needMessage(budget, "lots")).toBe("Give a number. Fix it to go on.");
    expect(needMessage(budget, 12.5)).toBeNull();
  });
});

describe("the client check of a stage draft", () => {
  const base = { name: "Qualified", type: "ongoing" as const, probability: 20 };

  it("is the check of before off the flag", () => {
    expect(validateStatusDraft({ ...base, required_fields: ["custom.budget"] }, "deal")).toContain(
      "cannot be required on a stage",
    );
    expect(validateStatusDraft({ ...base, required_fields: ["email"] }, "lead")).toBeNull();
  });

  it("takes each name that the Needs picker offers on the flag, for both kinds", () => {
    const deal = needOptions("deal", DEAL_DEFS).map((o) => o.key);
    expect(validateStatusDraft({ ...base, required_fields: ["amount", "custom.budget"] }, "deal", deal)).toBeNull();
    const lead = needOptions("lead", LEAD_DEFS).map((o) => o.key);
    expect(validateStatusDraft({ ...base, required_fields: ["email", "custom.visit"] }, "lead", lead)).toBeNull();
    expect(validateStatusDraft({ ...base, required_fields: ["amount"] }, "lead", lead)).toContain(
      "cannot be required on a stage",
    );
  });
});

// ── The Needs picker ────────────────────────────────────────────────────────

describe("the Needs picker of the stage editor", () => {
  const initial = useCrmStore.getInitialState();
  afterEach(() => {
    initial.settingsDrafts = {};
  });

  const form = (kind: "deal" | "lead", status: Status, rules?: { defs: FieldDef[] | null }) =>
    renderToStaticMarkup(
      createElement(NativeStageForm, {
        kind,
        status,
        saving: false,
        onSave: noop,
        onAdd: noop,
        onRemove: () => undefined,
        onCancel: () => undefined,
        rules,
      }),
    );

  it("is the box list of before off the flag, and a lead status has none", () => {
    const deal = form("deal", PROPOSAL);
    expect(deal).toContain("Fields a deal needs to enter this stage");
    expect(deal).not.toContain(">Needs<");
    const lead = form("lead", { ...PROPOSAL, required_fields: [] });
    expect(lead).not.toContain("Fields a deal needs");
    expect(lead).not.toContain(">Needs<");
  });

  it("lists the deal fields and the fields that the company made, in plain words", () => {
    const html = form("deal", PROPOSAL, { defs: DEAL_DEFS });
    expect(html).toContain(">Needs<");
    expect(html).toContain("A deal must have these before it can enter this stage.");
    for (const label of ["Amount", "Expected close date", "Company", "Owner", "Fields your company added", "Budget", "PO number"]) {
      expect(html).toContain(label);
    }
    expect(html).not.toContain("Old code");
    expect(html).not.toContain("Fields a deal needs to enter this stage");
    expect(html).not.toContain("custom.");
  });

  it("gives a lead status its own Needs", () => {
    const html = form("lead", { ...PROPOSAL, name: "Qualified", required_fields: ["email"] }, { defs: LEAD_DEFS });
    expect(html).toContain("A lead must have these before it can enter this status.");
    for (const label of ["Email", "Phone", "Lead source", "Visit"]) expect(html).toContain(label);
  });

  it("shows a held rule of a retired field, so it can be cleared", () => {
    const html = form("deal", { ...PROPOSAL, required_fields: ["custom.old_code"] }, { defs: DEAL_DEFS });
    expect(html).toContain("Old code");
    expect(html).toContain("(retired)");
  });

  it("reads the flag and the fields in the dialog, and sends lead needs on a create", () => {
    const source = read("./PipelineSettings.tsx");
    expect(source).toContain('const rulesOn = useStageRulesFlag(mode === "native");');
    expect(source).toContain("rules={rulesOn ? { defs } : undefined}");
    expect(source).toContain("} else if (rules && (draft.required_fields ?? []).length > 0) {");
  });
});

// ── The move dialog ─────────────────────────────────────────────────────────

describe("the move dialog", () => {
  const base = {
    statusName: "Proposal",
    needsReason: false,
    reasons: [],
    organizations: [],
    saving: false,
    onCancel: () => undefined,
    onConfirm: () => undefined,
  };
  const needs = stageNeeds({ custom: {} }, PROPOSAL, "deal", DEAL_DEFS);

  it("is the dialog of before off the flag", () => {
    const html = renderToStaticMarkup(createElement(MoveModal, { ...base, missing: ["amount"] }));
    expect(html).toContain("Proposal does not accept a deal without these.");
    expect(html).toContain("Amount (₹)");
    expect(html).not.toContain('role="alert"');
  });

  it("says the words of before for a lead off the flag, also with a noun", () => {
    // The page passes `noun` for each move. Off the flag there is no `needs`,
    // so a lost lead reads "A lost deal", as on main.
    const html = renderToStaticMarkup(
      createElement(MoveModal, { ...base, statusName: "Lost", needsReason: true, missing: [], noun: "lead" }),
    );
    expect(html).toContain("A lost deal needs a reason — it is what the funnel report is for.");
    expect(html).not.toContain("A lost lead");
  });

  it("asks for each need with the input of its type, and waits for each answer", () => {
    const html = renderToStaticMarkup(createElement(MoveModal, { ...base, missing: [], needs }));
    expect(html).toContain("Proposal needs these before a deal can enter it.");
    expect(html).toContain('<label class="block text-xs font-medium text-foreground">Amount</label>');
    expect(html).toContain(">Budget<");
    expect(html).toContain('aria-label="Budget"');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>[^<]*Move/);
  });

  it("names a lead, and shows why the last save was refused", () => {
    const html = renderToStaticMarkup(
      createElement(MoveModal, {
        ...base,
        missing: [],
        noun: "lead",
        needs: stageNeeds({ custom: {} }, { required_fields: ["email"] }, "lead", LEAD_DEFS),
        error: "Visit: give a date.",
      }),
    );
    expect(html).toContain("Proposal needs these before a lead can enter it.");
    expect(html).toContain('placeholder="name@example.com"');
    expect(html).toContain('role="alert"');
    expect(html).toContain("Visit: give a date.");
  });

  it("keeps the dialog open while the move saves, and on a refusal (page wiring)", () => {
    const page = read("../page.tsx");
    // Off the flag, the page computes no need and reads no field.
    expect(page).toContain('const stageRulesFlag = useStageRulesFlag(ctx.mode === "native");');
    expect(page).toContain('useFieldDefs(stageRulesFlag ? "deals" : null)');
    expect(page).toContain("const needs = stageRulesFlag && deal ? stageNeeds(");
    // The save of the needs is one PATCH, and a refusal keeps the dialog open.
    expect(page).toContain("await confirmNeeds(pendingMove, payload);");
    expect(page).toContain("setPendingMove({ ...pending, needs: asked ?? pending.needs, error: refused.message ?? api.TRY_AGAIN });");
    // A need that the board did not see opens the dialog from the refusal.
    expect(page).toContain("needsOfRefusal(refused.detail, kind, ruleDefsOf(entity))");
  });
});
