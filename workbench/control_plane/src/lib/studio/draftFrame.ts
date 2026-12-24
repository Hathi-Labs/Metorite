/**
 * The app pane of the Studio IDE (ONE-2, `ai_studio.md` §6.3 and §6.7). Pure: no React, no I/O.
 *
 * The middle pane draws the DRAFT in the app frame of §5.5 (`package-preview/AppFrame.tsx` in its
 * draft mode). The frame reads a `PackageDetail`. A published package gets its object rows from the
 * store. A draft has no rows yet, so this makes them from `manifest.objects`, and the manifest goes
 * through the same reader as `getPackage` (`manifestDetail`).
 *
 * The draft is the member's own, so the frame offers the owner's controls: the forms, the dialogs
 * and the record page. Every write still goes to the refusing door of `sampleRows.ts`.
 * `frameControls` drops each `object:<name>.history` and `object:<name>.runs` action, so the record
 * page mounts no Activity tab and no list of workflow runs: both read live records.
 */
import { draftObjects } from "./draftObjects";
import type { FieldSpec } from "./fieldCheck";
import type { PreviewControls } from "./packagePreview";
import { type ObjectRow, type PackageDetail, manifestDetail } from "./realDoor";
import type { StudioDataDoor } from "./dataDoor";
import { draftAsset } from "./realDoor";
import { makeRefusingDoor } from "./sampleRows";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The rows of the objects of a draft, as the store would give them after a publish. */
export function draftObjectRows(manifest: unknown): ObjectRow[] {
  const raw = isObject(manifest) && Array.isArray(manifest.objects) ? manifest.objects.filter(isObject) : [];
  const out: ObjectRow[] = [];
  for (const o of raw) {
    if (typeof o.name !== "string" || !o.name.trim()) continue;
    const name = o.name.trim();
    const fields = (Array.isArray(o.fields) ? o.fields.filter(isObject) : []).map((f) => ({
      ...f,
      key: String(f.key ?? ""),
      type: String(f.type ?? ""),
      label: typeof f.label === "string" ? f.label : null,
      required: f.required === true,
      many: f.many === true,
      options: Array.isArray(f.options) ? f.options.filter((x): x is string => typeof x === "string") : null,
      to: typeof f.to === "string" ? f.to : null,
      hot: f.hot === true,
    }));
    out.push({
      id: `draft:${name}`,
      name,
      label: typeof o.label === "string" && o.label.trim() ? o.label.trim() : null,
      fields: fields as ObjectRow["fields"],
      rules: Array.isArray(o.rules) ? o.rules.filter(isObject) : [],
    });
  }
  return out;
}

/** The name of the draft app, or "App". */
export function draftName(manifest: unknown): string {
  return isObject(manifest) && typeof manifest.name === "string" && manifest.name.trim() ? manifest.name.trim() : "App";
}

/** The detail of a draft, for the app frame. */
export function draftDetail(pkg: string, manifest: unknown): PackageDetail {
  return manifestDetail(pkg, draftName(manifest), "owner", manifest, draftObjectRows(manifest));
}

/** The controls of the frame: the owner's, with no action that reads the history or the runs of live records. */
export function frameControls(detail: Pick<PackageDetail, "actions">): PreviewControls {
  return { owner: true, actions: detail.actions.filter((a) => !/^object:[^.]+\.(history|runs)$/.test(String(a.uses))) };
}

/**
 * STU-CF-R3. The sample rows that the draft carries for each object (`samples` of the manifest), for the preview
 * doors. An object with none is left out. The live door never reads them.
 */
export function frameDoorSamples(manifest: unknown): Record<string, Record<string, unknown>[]> {
  const out: Record<string, Record<string, unknown>[]> = {};
  const raw = isObject(manifest) && Array.isArray(manifest.objects) ? manifest.objects.filter(isObject) : [];
  for (const o of raw) {
    if (typeof o.name !== "string" || !Array.isArray(o.samples)) continue;
    const rows = o.samples.filter(isObject).slice(0, 8);
    // STU-CF-R4: a row that the preview leaves out is named, never dropped in silence.
    if (rows.length < o.samples.length) {
      console.error(`${o.samples.length - rows.length} sample row(s) of ${o.name} are left out: a sample row is an object, and an object holds at most 8.`);
    }
    if (rows.length) out[o.name.trim()] = rows;
  }
  return out;
}

/** The ids of the actions that the draft declares, so a screen that names one is not flagged as unknown. */
export function frameDoorActions(manifest: unknown): string[] {
  const raw = isObject(manifest) && Array.isArray(manifest.actions) ? manifest.actions.filter(isObject) : [];
  return raw.map((a) => a.id).filter((x): x is string => typeof x === "string");
}

/** The fields of each object of the draft, for the refusing door. */
export function frameDoorFields(manifest: unknown): Record<string, FieldSpec[]> {
  return Object.fromEntries(draftObjects(manifest).map((o) => [o.name, o.fields]));
}

/** STU-CF-R3. The one line that the app page of a draft shows above its sample data. */
export const DRAFT_PAGE_LINE = "Draft. This shows sample data. Publish the app to use real records.";

/**
 * STU-CF-R3. The door of the app page (`/studio/package-preview`). A draft has no object rows, so the real door refuses
 * each `object:<o>.list`. The page reads a draft on the preview door with the app's own `samples`, the same door as the
 * app pane of the IDE. A live app keeps the real door (`real`, the door keeper's). `real` runs only for a live app.
 * Only a page on the code-first fact calls it (STU-LAND), so the preview door has the rows and the parts of that fact.
 */
export function pageDoorFor(
  pkg: string, detail: Pick<PackageDetail, "draft" | "draftHash" | "manifest">, real: () => StudioDataDoor,
): StudioDataDoor {
  if (!detail.draft) return real();
  return draftDoorFor(pkg, detail, true);
}

/**
 * The preview door of a draft: the app's own sample rows. The one call to the gateway reads a graphic of the
 * draft (STU-ART), a picture of the app itself.
 */
export function draftDoorFor(
  pkg: string, detail: Pick<PackageDetail, "draftHash" | "manifest">, codeFirst: boolean,
): StudioDataDoor {
  return Object.assign(makeRefusingDoor(`${pkg}:${detail.draftHash ?? "draft"}`, frameDoorFields(detail.manifest), {
    samples: frameDoorSamples(detail.manifest), actions: frameDoorActions(detail.manifest), codeFirst,
  }), { asset: draftAsset(pkg) });
}
