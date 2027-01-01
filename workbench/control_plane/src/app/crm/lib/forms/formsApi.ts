// ── The forms API the UI uses (CRM-M10, task 4942) ─────────────────────────
//
// ONE seam: `getFormsApi()` gives the gateway client of the member routes under
// `/api/crm/forms`. There is no environment switch and no mock in the app. A
// test and the browser rig answer these routes with the contract stub of
// `__fixtures__/formsStub.ts`.
//
// Each call goes through `call` of `../api`, so a refusal keeps
// its status and its code. `formsErrors.ts` turns them into words.

import { invalidate } from "@/lib/dataCache";
import { pageAccountHeaders } from "@/lib/pageAccount";
import { call, CrmError, listLeadPipelines, listOwners, listPipelines } from "../api";
import type {
  Form,
  FormEmbed,
  FormFieldType,
  FormIn,
  FormModuleMade,
  FormPage,
  FormTargetDef,
  FormTestResult,
  FormsApi,
  FormsLists,
  PictureMade,
  Retried,
  SubmissionPage,
} from "./types";

const at = (id: string) => `/forms/${encodeURIComponent(id)}`;
/** A call of WF-3c. Its 404 is a form that is gone, or a company whose forms keep no draft now. */
const draftCall = <T,>(path: string, init?: RequestInit) =>
  call<T>(path, init).catch((e: unknown) => {
    throw e instanceof CrmError && e.status === 404 ? new CrmError(e.message, 404, "drafts_off") : e;
  });
const post = <T,>(path: string) => call<T>(path, { method: "POST" });

/** The server stores `textarea` as the `studio_fields` type `longText`. The UI says `textarea`. */
function typeOf(value: string): FormFieldType {
  return (value === "longText" ? "textarea" : value) as FormFieldType;
}

/** A target with the field types in the words of the UI. */
function shown(target: FormTargetDef): FormTargetDef {
  return { ...target, fields: target.fields.map((f) => ({ ...f, types: f.types.map(typeOf) })) };
}

export function createFormsApi(): FormsApi {
  return {
    list: (cursor) => call<FormPage>(`/forms${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
    get: (id) => call<Form>(at(id)),
    // The first save names the organization that its page was opened for.
    create: (input: FormIn) =>
      call<Form>("/forms", { method: "POST", headers: pageAccountHeaders(), body: JSON.stringify(input) }),
    update: (id, input, version) =>
      call<Form>(at(id), { method: "PATCH", body: JSON.stringify({ ...input, version }) }),
    publish: (id, version) => call<Form>(`${at(id)}/publish`, { method: "POST", body: JSON.stringify({ version }) }),
    // WF-3c: the draft and the old versions of a live form (`routes/crm/form_versions.py`).
    savePending: (id, keys, version, rebase) =>
      draftCall<Form>(`${at(id)}/pending`, { method: "PUT", body: JSON.stringify({ ...keys, version, ...(rebase ? { rebase } : {}) }) }),
    dropPending: (id, version) => draftCall<Form>(`${at(id)}/pending?version=${version}`, { method: "DELETE" }),
    updateLive: (id, version) => draftCall<Form>(`${at(id)}/update`, { method: "POST", body: JSON.stringify({ version }) }),
    versions: (id) => draftCall(`${at(id)}/versions`),
    version: (id, number) => draftCall(`${at(id)}/versions/${number}`),
    restore: (id, number, version) => draftCall(`${at(id)}/versions/${number}/restore`, { method: "POST", body: JSON.stringify({ version }) }),
    pause: (id) => post<Form>(`${at(id)}/pause`),
    close: (id) => post<Form>(`${at(id)}/close`),
    rotateToken: (id) => post<{ token: string }>(`${at(id)}/rotate-token`),
    approveMail: (id, version) =>
      call<Form>(`${at(id)}/confirmation-mail/approve`, { method: "POST", body: JSON.stringify({ version }) }),
    remove: async (id) => {
      await call<void>(at(id), { method: "DELETE" });
    },
    makeModule: async (id, body) => {
      const made = await call<FormModuleMade>(`${at(id)}/module`, { method: "POST", body: JSON.stringify(body) });
      // The rail of the CRM lists the modules.
      invalidate("crm:modules");
      return { ...made, target: shown(made.target) };
    },
    embed: (id) => call<FormEmbed>(`${at(id)}/embed`),
    // Not `call`: the answer is a page and not JSON, and a preview changes
    // nothing, so it must not drop the counts of the saved views.
    preview: async (input, signal) => {
      const res = await fetch("/api/crm/forms/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(input),
        signal,
      });
      // A lapsed sign-in answers with the page of another route.
      const html = res.headers.get("content-type")?.startsWith("text/html");
      if (!res.ok || res.redirected || !html) throw new Error("The preview did not load.");
      return res.text();
    },
    picture: (data, name) => call<PictureMade>("/forms/pictures", { method: "POST", body: JSON.stringify({ data, name }) }),
    pictureNames: (ids) => call(`/forms/pictures?ids=${ids.map(encodeURIComponent).join(",")}`),
    retrySubmission: (id, submissionId) => post<Retried>(`${at(id)}/submissions/${encodeURIComponent(submissionId)}/retry`),
    submissions: (id, cursor, failed, since) =>
      call<SubmissionPage>(`${at(id)}/submissions?detail=1${failed ? "&failed=1" : ""}${since ? `&since=${since}` : ""}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    test: (id, body) => call<FormTestResult>(`${at(id)}/test`, { method: "POST", body: JSON.stringify(body) }),
    // Built here and not read from `svg_url`: the browser reaches the gateway through the BFF only.
    qrUrl: (id, tag) => `/api/crm${at(id)}/qr.svg${tag ? `?tag=${encodeURIComponent(tag)}` : ""}`,
    async lists(): Promise<FormsLists> {
      const [pipelines, leadPipelines, owners, targets] = await Promise.all([
        listPipelines(),
        listLeadPipelines(),
        listOwners(),
        call<{ items: FormTargetDef[] }>("/forms/targets"),
      ]);
      return {
        pipelines: pipelines ?? [],
        leadPipelines: leadPipelines ?? [],
        // Only a member can own a lead (422 `owner_not_member`).
        owners: owners.filter((o) => o.member),
        targets: targets.items.map(shown),
      };
    },
  };
}

const api = createFormsApi();

export function getFormsApi(): FormsApi {
  return api;
}
