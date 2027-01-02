"use client";

/**
 * /studio/package-preview — the Table, Form and Detail on the real records of a
 * package (`specs/ai_studio.md` §14 D2b-1, slice STU-D2b).
 *
 * `?pkg=<id>&object=<name>` picks the package and the object. The page reads
 * the packages of the member (`GET /api/studio/packages`), then the object rows
 * of the package, and draws the three blocks on the real door
 * (`lib/studio/realDoor.ts`). The Table lists the records and edits a cell in
 * place. The Form creates a record, and edits the one picked in the Detail
 * sheet. The Detail sheet holds the Delete button, which asks first.
 *
 * The Board (D3b) groups the records by the first select field of the object. A drop runs one
 * `object:<name>.update` on the same door.
 *
 * A viewer (WS-STU J2a) reads an app that another member owns, through an install. The
 * package answer says `access: viewer`. The page then reads only: the door holds the list
 * and the get, the Table and the Board do not edit, and the page draws no Form, no Edit, no
 * record delete, no IDE link and no app delete. One line says that the owner changes the app.
 *
 * STU-RUN-2 (task 6019). The page draws the PUBLISHED version of the app, for its owner too (`getLivePackage`). An
 * app that was never published draws its draft on sample rows, for an org on the code-first fact. The hidden frames
 * of the layout probe are the one other place here that draws a draft, on sample rows too (`draftProbeOn`).
 *
 * It builds no view-to-node mapper and reads no page of the app. With
 * `NEXT_PUBLIC_STUDIO_APP_FRAME=1` it hands the package to `AppFrame.tsx` (STU-AF1), which
 * draws the pages of the app through `StudioPage`. It is no pane, so `nav.ts` does not list it, and the access gate of
 * `/studio` covers it (`page.test.ts` holds both). An org outside `STUDIO_ORGS`
 * gets 404 from the gateway, and the page shows an empty state with no error.
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState, useSyncExternalStore } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import AppFrame, { framedNow } from "./AppFrame";
import LayoutProbe from "@/components/studio/LayoutProbe";
import GenerativeUINode from "@/components/GenerativeUINode";
import { EmptyState } from "@/components/EmptyState";
import DeleteRecordButton from "@/components/studio/DeleteRecordButton";
import RecordsStatus from "@/components/studio/RecordsStatus";
import StudioDetail from "@/components/studio/StudioDetail";
import StudioForm from "@/components/studio/StudioForm";
import AppAccessButton from "@/components/studio/AppAccessDialog";
import AppConnectCard from "@/components/studio/AppConnectCard";
import DeletePackageButton from "@/components/studio/DeletePackageButton";
import AppInstallBar from "@/components/studio/AppInstallBar";
import InstallConsent, { RunAsConsent } from "@/components/studio/InstallConsent";
import { runAsConsentOn } from "@/lib/studio/installConsent";
import { objectLabels } from "@/lib/studio/installWords";
import { INSTALL_WORDS_ON } from "@/lib/studio/installWordsFlag";
import { SHARE_ON } from "@/lib/studio/shareFlag";
import PackageLifetimeBar from "@/components/studio/PackageLifetimeBar";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { tableBlock } from "@/lib/studio/blocks";
import { noListLine } from "@/lib/studio/packageLibrary";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type Row, moreLine, rowsMeta, sourceKey } from "@/lib/studio/dataDoor";
import { computedKeys } from "@/lib/studio/inlineEdit";
import { relationTargets } from "@/lib/studio/relationPick";
import {
  VIEWER_NO_OBJECT, boardNext, detailFields, fieldSpecs, formFields, missingObjectNote, noBoardReason, objectBoardBlock, pickObject,
  previewControls, previewHref, readableDetail, recordName, tableFields,
} from "@/lib/studio/packagePreview";
import { buildHref } from "@/lib/studio/packageDraft";
import { DRAFT_PAGE_LINE, draftDoorFor, pageDoorFor } from "@/lib/studio/draftFrame";
import { draftProbeOn } from "@/lib/studio/layoutProbe";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import {
  STUDIO_OFF, createDoorKeeper, getLivePackage, getPackage, listPackages, verbMap,
} from "@/lib/studio/realDoor";
import { hiddenWords, hidesRecords, mayWrite, readOnlyWords, seesNothing, writesAny } from "@/lib/studio/memberCan";
import { useCachedResource } from "@/lib/useCachedResource";
import { invalidate } from "@/lib/dataCache";
import { APP_PAGE_KEY_PREFIX } from "@/lib/studio/liveKey";
import { FEED_CACHE } from "@/lib/shell/feed";
import { NEEDS_CACHE } from "@/lib/shell/needs";

const PAGE_LIMIT = 100;
/** STU-AF1: the app frame draws the manifest pages. Off, the page draws the object preview below. */
const APP_FRAME = process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1";
// STU-B6c-3b review R1: the frame gets the consent line only while its switch is on, so the
// frame of every other org keeps its top edge.
const RUN_AS_LINE = runAsConsentOn(process.env.NEXT_PUBLIC_STUDIO_RUN_AS_CONSENT);
const PANEL = "rounded-xl border border-border bg-card p-3 sm:p-4";

/** The app page. The title is the name of the package, and a page with no package yet is "App". */
function Shell({ children, note, title, actions }: {
  children: React.ReactNode; note?: React.ReactNode; title?: string; actions?: React.ReactNode;
}) {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title={title?.trim() || "App"} back={{ href: "/studio", label: "Back to Studio" }} actions={actions} />
      <div className="pb-askbar flex flex-1 flex-col gap-3 overflow-y-auto p-3 sm:gap-4 sm:p-4">
        {note ? <div className="flex flex-wrap items-center gap-2">{note}</div> : null}
        {children}
      </div>
    </div>
  );
}

function Off() {
  return (
    <Shell>
      <EmptyState icon="Inbox" message="AI Studio is not on for your workspace." />
    </Shell>
  );
}

/**
 * STU-B6c-3b: a consent or a withdraw changes what needs the member. Drop the needs key and the
 * feed key, and each shell reader that watches them reads again (`dataCache.invalidate`).
 */
const noSubscribe = () => () => {};

const rereadNeeds = (): void => {
  invalidate(NEEDS_CACHE);
  invalidate(FEED_CACHE);
};

function Records({ pkg, objectName, scope }: { pkg: string; objectName: string | null; scope: string }) {
  const router = useRouter();
  // STU-RUN-2: the published version. A frame of the layout probe reads the draft of the owner instead.
  const search = useSearchParams().toString();
  const framed = useSyncExternalStore(noSubscribe, framedNow, () => false);
  const look = draftProbeOn(search, framed);
  const detail = useCachedResource(`${APP_PAGE_KEY_PREFIX}${pkg}${look ? ":draft" : ""}`, async () => {
    if (!look) return getLivePackage(pkg);
    const found = await getPackage(pkg);
    return found.access === "owner" ? { ...found, draft: true } : found;
  });
  // One door while the actions stay the same: a focus read of the package gives a new object,
  // and a new door would reset the edit store and the delete flow.
  const [keeper] = useState(() => createDoorKeeper());
  // J2a: a viewer reads an app that another member owns. Its door holds the reads only, and the
  // page draws no edit, no delete and no IDE for it.
  const controls = useMemo(() => previewControls(detail.data?.access ?? "owner", detail.data?.actions, detail.data?.can),
    [detail.data?.access, detail.data?.actions, detail.data?.can]);
  // STU-CF-R3, dark by STU-LAND (task 5554): for an org on STUDIO_CODE_FIRST_ORGS a draft has no records, so its page
  // reads the app's own samples. A live app keeps the real door. Each other org reads the real door, as on main.
  const codeFirst = useStudioCodeFirstOn();
  // SHARE-2c-2: the objects say which sensitive fields this member reads. With no level it is `detail.data`.
  const d = useMemo(() => (detail.data ? readableDetail(detail.data) : undefined), [detail.data]);
  const door = useMemo(
    () => (d ? (look && d.access === "owner" ? draftDoorFor(pkg, d, codeFirst) : codeFirst ? pageDoorFor(pkg, d, () => keeper(pkg, controls.actions, true, d.connectionReads)) : keeper(pkg, controls.actions, false, d.connectionReads)) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [look, codeFirst, pkg, d?.draft, d?.draftHash, d?.manifest, d?.connectionReads, keeper, controls.actions],
  );
  const draftLine = codeFirst && d?.draft && !look ? <p role="status" className="text-xs text-muted-foreground">{DRAFT_PAGE_LINE}</p> : null;
  // SHARE-1g-2: with no object in the address, a member starts on the first object that the roles let them see.
  const object = d ? pickObject(d.objects, objectName ?? d.objects.find((o) => !hidesRecords(controls, o.name, d.objects))?.name ?? null) : undefined;
  const hidden = !!d && !!object && hidesRecords(controls, object.name, d.objects);
  const fields = useMemo(() => (object ? fieldSpecs(object) : []), [object]);
  const computed = useMemo(() => computedKeys(object?.rules), [object?.rules]);
  const targets = useMemo(() => relationTargets(detail.data?.objects ?? [], controls.actions, controls), [detail.data?.objects, controls]);
  // One page holds at most 100 records, the most that the store gives. The Table and the Board read it.
  const list = useMemo(() => ({ action: `object:${object?.name ?? "none"}.list`, args: { limit: PAGE_LIMIT } }), [object?.name]);
  const canUpdate = !!object && verbMap(controls.actions)[`object:${object.name}.update`] !== undefined;
  // SHARE-1f-2: a viewer sees a control only for a verb that `can` opens. The owner sees each one, as before.
  const may = { create: false, update: false, delete: false };
  for (const verb of ["create", "update", "delete"] as const) may[verb] = !!object && mayWrite(controls, object.name, verb);
  const node = useMemo(
    () => tableBlock(tableFields(fields), list, object?.label ?? object?.name,
      { editable: canUpdate, computed: [...computed] }),
    [fields, list, object?.label, object?.name, computed, canUpdate],
  );
  const board = useMemo(() => objectBoardBlock(object ?? { name: "none" }, fields, computed, list, canUpdate),
    [object, fields, computed, list, canUpdate]);
  const canList = !!object && verbMap(controls.actions)[`object:${object.name}.list`] !== undefined;
  const rows = useCachedResource<Row[]>(
    // The app frame reads through its own lens (STU-AF4), so this unfiltered read would be a second one.
    door && object && canList && !hidden && !APP_FRAME ? sourceKey(door, list) : null,
    () => (door as NonNullable<typeof door>).read(list),
  );
  const [picked, setPicked] = useState("");
  // After a delete the page leaves. It says so, and never "not available", while it leaves.
  const [deleted, setDeleted] = useState(false);
  const onDeleted = () => { setDeleted(true); router.push("/studio"); };
  const [editing, setEditing] = useState(false);
  // The owner's actions of the top bar. A viewer gets none (J2a).
  // STU-UX-1 (dark by STU-LAND): with the plain-words dialog on, the install and the end date sit in
  // the owner bar. Off, the page holds the install panel and the end-date bar, as before.
  const ownerBar = controls.owner ? (
    <>
      {INSTALL_WORDS_ON && <AppInstallBar pkg={pkg} purpose={detail.data?.purpose} labels={objectLabels(detail.data?.objects ?? [])} />}
      <AppAccessButton pkg={pkg} name={detail.data?.name ?? ""} app={{ purpose: detail.data?.purpose, labels: objectLabels(detail.data?.objects ?? []) }} />
      <Button variant="secondary" size="sm" icon="Code" href={buildHref(pkg)}>Open in Studio IDE</Button>
      <DeletePackageButton id={pkg} onDeleted={onDeleted} />
    </>
  ) : undefined;

  if (deleted) return <Shell><EmptyState icon="PackageOpen" message="This app was deleted." /></Shell>;
  // A 404 over cached data is a package that is gone: never draw the old rows (BETA-1).
  if (detail.error === STUDIO_OFF || (detail.error && detail.data === undefined)) {
    if (detail.error === STUDIO_OFF) {
      return <Shell><EmptyState icon="PackageOpen" message="This package is not available to you." /></Shell>;
    }
    return <Shell><RecordsStatus loading={false} error={detail.error} onRetry={detail.refresh} /></Shell>;
  }
  if (!detail.data || !door) {
    return <Shell><RecordsStatus loading error={null} onRetry={detail.refresh} /></Shell>;
  }
  // STU-B6c-3b review R1: the needs row links here, so the frame shows the consent line too.
  if (APP_FRAME) {
    return <>
      <LayoutProbe draftHash={detail.data.draftHash} />
      <AppFrame pkg={pkg} detail={detail.data} door={door} controls={controls} onDeleted={onDeleted}
        above={controls.owner || RUN_AS_LINE ? <>
          {draftLine}
          {controls.owner ? <AppConnectCard pkg={pkg} /> : null}
          <RunAsConsent pkg={pkg} scope={scope} onDone={rereadNeeds} />
        </> : undefined} />
    </>;
  }
  if (!object) {
    return (
      <Shell title={detail.data.name} actions={ownerBar}>
        {draftLine}
        {controls.owner ? <AppConnectCard pkg={pkg} /> : null}
        {INSTALL_WORDS_ON || SHARE_ON ? null : controls.owner ? <InstallConsent pkg={pkg} scope="org" /> : null}
        <RunAsConsent pkg={pkg} scope={scope} onDone={rereadNeeds} />
        <EmptyState icon="PackageOpen" message={controls.owner
          ? "This app keeps no records yet. Tell Mira what it must keep, then publish it." : VIEWER_NO_OBJECT} />
      </Shell>
    );
  }

  const all = rows.data ?? [];
  const record = all.find((r) => r.id === picked) ?? all[0];
  const names = rowsMeta(rows.data)?.names;
  const note = missingObjectNote(detail.data.objects, objectName);
  const objectPicks = detail.data.objects.map((o) => ({ value: o.name, label: o.label ?? o.name }));
  const title = detail.data.name;

  return (
    <Shell title={title} actions={ownerBar} note={
      <>
        <SelectButton label="Kind of record" value={object.name} widthClass="w-48" options={objectPicks}
          onChange={(v) => router.replace(previewHref(pkg, v))} />
        {note ? <span role="status" className="text-xs text-muted-foreground">{note}</span> : null}
        {writesAny(controls) || seesNothing(controls, detail.data.objects) ? null : <span role="status" className="text-xs text-muted-foreground">{readOnlyWords({ ...controls, objects: detail.data.objects })}</span>}
      </>
    }>
      {draftLine}
      {controls.owner ? <AppConnectCard pkg={pkg} /> : null}
      {INSTALL_WORDS_ON ? null : <PackageLifetimeBar pkg={pkg} />}
      {INSTALL_WORDS_ON || SHARE_ON ? null : controls.owner ? <InstallConsent pkg={pkg} scope="org" /> : null}
      <RunAsConsent pkg={pkg} scope={scope} onDone={rereadNeeds} />
      {hidden ? (
        <EmptyState icon="Lock" message={seesNothing(controls, detail.data.objects) ? readOnlyWords({ ...controls, objects: detail.data.objects }) : hiddenWords(controls, object.name)} />
      ) : !canList ? (
        <p role="status" className={`${PANEL} text-sm text-muted-foreground`}>{noListLine(object.label ?? object.name, controls.owner)}</p>
      ) : (
      <StudioDataContext.Provider value={door}>
        <section aria-label="Table" className={PANEL}>
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-foreground">Table</h2>
            <RecordsStatus loading={rows.loading} error={null} onRetry={rows.refresh} />
          </div>
          <GenerativeUINode spec={node} />
          {moreLine(rows.data) ? <p role="status" className="mt-2 text-xs text-muted-foreground">{moreLine(rows.data)}</p> : null}
          {may.update ? (
            <p className="mt-3 text-xs text-muted-foreground">
              Click a cell to edit it. A text cell saves on Enter. Escape cancels. A refused edit puts the old value back.
            </p>
          ) : null}
        </section>

        <section aria-label="Board" className={PANEL}>
          <h2 className="mb-2 text-sm font-semibold text-foreground">Board</h2>
          {board ? (
            <>
              {rows.error && rows.data === undefined ? (
                <p className="text-xs text-muted-foreground">The Table above says why the records did not load.</p>
              ) : <GenerativeUINode spec={board} />}
              {may.update ? (
                <p className="mt-3 text-xs text-muted-foreground">
                  Drag a card to another lane, or press Space on a card, then the arrow keys, then Space.
                  A drop saves at once. A refused move puts the card back.
                </p>
              ) : null}
            </>
          ) : (
            <p className="text-xs text-muted-foreground">
              {noBoardReason(fields)} {boardNext(controls.owner)}
            </p>
          )}
        </section>

        <div className={may.create ? "grid grid-cols-1 gap-3 sm:gap-4 xl:grid-cols-2" : "grid grid-cols-1 gap-3 sm:gap-4"}>
          {may.create ? (
            <section aria-label="Form" className={PANEL}>
              <StudioForm fields={formFields(fields, computed)} door={door} action={`object:${object.name}.create`} targets={targets}
                declared={detail.data?.objectNames}
                title={`New ${object.label ?? object.name}`} submitLabel="Add record" savedMessage="Record added" />
            </section>
          ) : null}

          <section aria-label="Detail" className={PANEL}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">Detail</h2>
              <SelectButton label="Record" value={record ? String(record.id) : ""} widthClass="w-48"
                options={all.map((r) => ({ value: String(r.id), label: recordName(fields, r, names) }))}
                onChange={(v) => { setPicked(v); setEditing(false); }} />
            </div>
            {record ? (
              <div className="space-y-3">
                {editing && may.update ? (
                  <StudioForm key={String(record.id)} fields={formFields(fields, computed)} door={door}
                    action={`object:${object.name}.update`} initial={record} names={names} targets={targets} extraArgs={{ id: record.id }}
                    declared={detail.data?.objectNames}
                    title="Edit record" submitLabel="Save changes" savedMessage="Changes saved"
                    onSaved={() => setEditing(false)} />
                ) : (
                  <StudioDetail fields={detailFields(fields)} record={record} names={names} />
                )}
                {may.update || may.delete ? (
                  <div className="flex flex-wrap items-center gap-2">
                    {may.update ? (
                      <Button type="button" variant="secondary" size="sm" icon={editing ? "X" : "Pencil"}
                        onClick={() => setEditing((e) => !e)}>
                        {editing ? "Stop editing" : "Edit in form"}
                      </Button>
                    ) : null}
                    {may.delete ? (
                      <DeleteRecordButton door={door} object={object.name} id={String(record.id)}
                        title={recordName(fields, record, names)} onDeleted={() => { setPicked(""); setEditing(false); }} />
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : (
              <EmptyState icon="Inbox" message="No record to show yet" />
            )}
          </section>
        </div>
      </StudioDataContext.Provider>
      )}
    </Shell>
  );
}

function Picker() {
  const router = useRouter();
  const found = useCachedResource("studio:package-preview:packages", () => listPackages());
  if (found.error && found.data === undefined) {
    return <Shell><RecordsStatus loading={false} error={found.error} onRetry={found.refresh} /></Shell>;
  }
  if (!found.data) return <Shell><RecordsStatus loading error={null} onRetry={found.refresh} /></Shell>;
  if (found.data.length === 0) {
    return (
      <Shell>
        <EmptyState icon="PackageOpen" message="You have no package yet. Make and publish one, then reload." />
      </Shell>
    );
  }
  return (
    <Shell>
      <section aria-label="Packages" className={PANEL}>
        <h2 className="mb-2 text-sm font-semibold text-foreground">Pick a package</h2>
        <SelectButton label="Package" value="" prompt="Choose a package" widthClass="w-64"
          options={found.data.map((p) => ({
            value: p.id, label: p.name || p.id, hint: p.live_version ? `v${p.live_version}` : "not published",
          }))}
          onChange={(id) => router.replace(previewHref(id))} />
      </section>
    </Shell>
  );
}

function PreviewBody() {
  const params = useSearchParams();
  const pkg = params.get("pkg");
  const objectName = params.get("object");
  // STU-B6c-3b: the Studio needs row of a group install names its scope. Each other link is the org.
  const scope = params.get("scope")?.startsWith("group:") ? (params.get("scope") as string) : "org";
  const packages = useCachedResource("studio:package-preview:packages", () => listPackages());
  // The switch is off for this org: the list answers 404 and the page says so.
  if (packages.error === STUDIO_OFF) return <Off />;
  return pkg ? <Records pkg={pkg} objectName={objectName} scope={scope} /> : <Picker />;
}

export default function PackagePreviewPage() {
  return (
    <Suspense fallback={null}>
      <PreviewBody />
    </Suspense>
  );
}
