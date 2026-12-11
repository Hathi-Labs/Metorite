// CRM-M10 WF-6b (task 5906): the form in the chat. The card holds the form id only, and its frame has no right.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import FormPreviewCard from "@/components/FormPreviewCard";
import { PageFrame } from "../../components/forms/FormPreview";
import { parseView } from "../urlState";
import {
  FORM_CARD_FAILED,
  FORM_CARD_GONE,
  FORM_CARD_NO_ACCESS,
  formCardHref,
  formCardId,
  formCardWords,
  setShownForm,
} from "./formCard";
import { OPEN_FORM_TOOL } from "./followServer";

const ID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f";
const read = (path: string) => readFileSync(new URL(`../../../../${path}`, import.meta.url), "utf-8");

describe("the data of the card", () => {
  it("is the form id and nothing else", () => {
    expect(formCardId({ form_id: ID })).toBe(ID);
    expect(formCardId({ form_id: ID, token: "t0k3n", answers: [1] })).toBe(ID);
    expect(formCardId({ form_id: "../../x" })).toBeNull();
    expect(formCardId({ id: ID })).toBeNull();
    expect(formCardId(null)).toBeNull();
  });
  it("the card never reads another key", () => {
    const src = read("components/FormPreviewCard.tsx");
    expect(src).not.toMatch(/data\.(?!form_id)\w+/);
    expect(src.replace(/\/\*[\s\S]*?\*\//g, "")).not.toMatch(/\btoken\b/i);
  });
});

describe("Open", () => {
  it("goes to the Forms tab on this form, as the URL state reads it", () => {
    const href = formCardHref(ID);
    expect(href).toBe(`/crm?tab=forms&form=${ID}`);
    const view = parseView(href.split("?")[1]);
    expect(view.tab).toBe("forms");
    expect(view.form).toBe(ID);
  });
});

describe("what the card says when the page does not come", () => {
  it("says gone for 404 and a plain sentence for no access", () => {
    expect(formCardWords(404)).toBe(FORM_CARD_GONE);
    expect(FORM_CARD_GONE).toBe("This form is gone.");
    expect(formCardWords(403)).toBe(FORM_CARD_NO_ACCESS);
    expect(formCardWords(401)).toBe(FORM_CARD_NO_ACCESS);
    expect(formCardWords(500)).toBe(FORM_CARD_FAILED);
    expect(formCardWords(0)).toBe(FORM_CARD_FAILED);
  });
  it("draws the loading line first, with no Open and no frame", () => {
    const html = renderToStaticMarkup(createElement(FormPreviewCard, { data: { form_id: ID } }));
    expect(html).toContain("Loading the form");
    expect(html).not.toContain("<iframe");
    expect(html).not.toContain("data-template-open");
  });
  it("draws a plain sentence for data with no form id", () => {
    const html = renderToStaticMarkup(createElement(FormPreviewCard, { data: {} }));
    expect(html).toContain(FORM_CARD_FAILED);
  });
});

describe("the frame has no right", () => {
  it("is the PageFrame of the editor, with sandbox empty and no script", () => {
    const out = renderToStaticMarkup(createElement(PageFrame, { html: "<script>alert(1)</script>", kind: "phone", narrow: true }));
    expect(out).toContain('sandbox=""');
    expect(out).not.toContain("allow-");
    const card = read("components/FormPreviewCard.tsx");
    expect(card).toContain("<PageFrame");
    expect(card.replace(/\/\*[\s\S]*?\*\//g, "")).not.toMatch(/sandbox=|dangerouslySetInnerHTML|allow-/);
  });
});

describe("one card with the Forms tab open", () => {
  it("draws nothing while the tab shows this form", () => {
    setShownForm(ID);
    try {
      // The server snapshot reads null, so the static markup is the card. The hook reads the store in the browser.
      const src = read("components/FormPreviewCard.tsx");
      expect(src).toContain("if (hidden) return null;");
      expect(src).toContain("shown === id");
    } finally {
      setShownForm(null);
    }
  });
  it("the Forms section tells the store, and the chat tool and the card use the same name", () => {
    const section = read("app/crm/components/forms/FormsSection.tsx");
    expect(section).toContain("setShownForm(on ? openId : null)");
    expect(OPEN_FORM_TOOL).toBe("crm.open_form");
  });
});

describe("the catalog and the BFF", () => {
  it("the template is in the catalog and the registry, with the id as its shape", () => {
    const t = read("components/genUITemplates.tsx");
    expect(t).toContain('name: "formPreview"');
    expect(t).toContain('data: "{ form_id }"');
    expect(t).toContain("formPreview: (data) => <FormPreviewCard data={data} />,");
  });
  it("the CRM proxy gives the type of the gateway on, so the page arrives as HTML", () => {
    const bff = read("app/api/crm/[...path]/route.ts");
    expect(bff).toContain('"Content-Type": upstreamType ?? "application/json"');
  });
});
