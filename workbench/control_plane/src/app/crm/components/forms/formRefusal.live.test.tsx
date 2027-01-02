/**
 * MT-1k: the form editor after a 409 `other_organization`. The sentence shows
 * beside the Save button, and the typed name stays. The real editor and the real
 * client run here. The cards that this test does not press are stand-ins.
 *
 * Mutation (it turns this file red): `formsErrorMessage` drops `e.message`, or
 * the editor puts the saved form back after an error.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/components/OrgBrandLockup", () => ({ default: () => null, useOrgBranding: () => null }));
vi.mock("@/components/ui/SelectButton", async (real) => ({ ...(await real<object>()), default: () => null, SelectButton: () => null }));
vi.mock("@/components/ui/ConfirmDialog", () => ({ default: () => null }));
vi.mock("./FormPreview", async (real) => ({ ...(await real<object>()), default: () => null }));
vi.mock("./LookCard", async (real) => ({ ...(await real<object>()), default: () => null }));
vi.mock("./PlacePicker", async (real) => ({ ...(await real<object>()), default: () => null }));
vi.mock("./RoutingRules", async (real) => ({ ...(await real<object>()), default: () => null }));
vi.mock("./FieldRow", async (real) => ({ ...(await real<object>()), default: () => null }));
// Not the real one: it loads the mail client, which reads `window.location`, and the small DOM has none.
vi.mock("./ThankYouMailCard", () => ({ default: () => null, ThankYouMailSection: () => null }));

import { LEAD_PIPELINES, OWNERS, PIPELINES, seedForms, TARGETS } from "../../lib/forms/__fixtures__/formsStub";
import { getFormsApi } from "../../lib/forms/formsApi";
import type { FormIn } from "../../lib/forms/types";
import FormEditor from "./FormEditor";

const SENTENCE =
  "Your account changed since you opened this page, so nothing was saved. Copy your text, then load the page again.";
let root: Root;
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("shows the sentence and keeps the name", async () => {
  const fetchMock = vi.fn(async () =>
    new Response(JSON.stringify({ detail: { code: "other_organization", message: SENTENCE } }), { status: 409 }));
  vi.stubGlobal("fetch", fetchMock);
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () =>
    root.render(createElement(FormEditor, {
      form: seedForms().find((f) => f.id === "form-draft")!,
      lists: { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS },
      tab: "edit", onTab: () => {}, onBack: () => {},
      onReload: vi.fn(), onStatus: vi.fn(), onRotate: vi.fn(),
      // The first save of a form, as `FormsSection` sends it.
      onSave: (input: FormIn) => getFormsApi().create(input),
    })));

  const name = () => box.querySelector('[placeholder="Website contact form"]')!;
  // A browser gives an input with no type the type "text", and React asks for it.
  name().type = "text";
  await act(async () => name().enter("Autumn sign-up"));
  await act(async () => box.querySelectorAll("button").find((b) => b.textContent.trim() === "Save")!.press());
  await act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(box.querySelectorAll('[role="alert"]').some((a) => a.textContent.includes(SENTENCE))).toBe(true);
  expect(name().value).toBe("Autumn sign-up");
});
