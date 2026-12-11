"use client";

/**
 * The old versions of a live form (CRM-M10 WF-3c, task 6092). A version is one Update. The member picks one,
 * sees its page and what goes back, and presses "Go back to this". That fills the changes that are not
 * published, and the live page moves only at Update.
 *
 * With `changes` (task 5671), an admin also sees who made, published, paused or changed the form. It is the
 * one Change history list. An Update is a version, so it is in the versions only.
 */

import { useEffect, useState } from "react";

import { ModeSwitch } from "@/components/ModeSwitch";
import { StatusChip } from "@/components/StatusChip";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";
import { Skeleton } from "@/components/ui/Skeleton";
import { accentForHue } from "@/lib/statusAccent";
import { modelOf } from "../../lib/forms/editorState";
import { isVersion, versionModel, versionWords, whatChanges, whenWords, type FormVersion, type FormVersionFull } from "../../lib/forms/drafts";
import { getFormsApi } from "../../lib/forms/formsApi";
import { formsErrorMessage } from "../../lib/forms/formsErrors";
import type { Form, FormsLists } from "../../lib/forms/types";
import { ChangesOfOne } from "../ChangeHistory";
import { ChangeList } from "./DraftBar";
import FormPreview from "./FormPreview";

export const NO_VERSIONS = "No older version yet. Each Update keeps one here, so you can go back.";
export const REPLACES = "It replaces your changes that are not published.";
export const CHANGES_NOTE = "Who made, published, paused or changed this form.";
export const IN_VERSIONS = "Each Update is in Versions.";

export default function HistoryPanel({ versions = true, changes = false, form, lists, unpublished, canGoBack, onClose, onRestore }: { /** The old versions. Off: a form that no Update can change yet. */ versions?: boolean; /** Who changed the form, for an admin. */ changes?: boolean; form: Form; lists: FormsLists; /** Changes wait, or the member has edits. "Go back" replaces them, so it asks. */ unpublished: boolean; /** A live or a paused form. */ canGoBack: boolean; onClose: () => void; /** It throws a refusal. */ onRestore: (number: number) => Promise<void> }) {
  const [all, setAll] = useState<FormVersion[] | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [one, setOne] = useState<FormVersionFull | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // Counts the tries of one version that did not load.
  const [again, setAgain] = useState(0);

  const [side, setSide] = useState<"versions" | "changes">(versions ? "versions" : "changes");

  useEffect(() => {
    if (!versions) return;
    let live = true;
    getFormsApi()
      .versions(form.id)
      .then((r) => live && setAll(r.items))
      .catch((e: unknown) => live && setError(formsErrorMessage(e, "The history did not load.")));
    return () => {
      live = false;
    };
  }, [form.id, attempt, versions]);

  useEffect(() => {
    if (picked === null) return;
    let live = true;
    getFormsApi()
      .version(form.id, picked)
      .then((r) => live && setOne(r))
      .catch((e: unknown) => live && setError(formsErrorMessage(e, "The version did not load.")));
    return () => {
      live = false;
    };
  }, [form.id, picked, again]);

  function pick(number: number | null) {
    // The version on screen stays. A press on one that failed reads it again.
    if (number === picked && one) return;
    if (number === picked) setAgain((n) => n + 1);
    setOne(null);
    setError(null);
    setPicked(number);
  }

  async function goBack() {
    if (!one) return;
    setAsking(false);
    setBusy(true);
    setError(null);
    try {
      await onRestore(one.number);
    } catch (e) {
      setError(formsErrorMessage(e, "The form did not go back."));
    } finally {
      setBusy(false);
    }
  }

  const row = all?.find((v) => v.number === picked) ?? null;
  const back = one ? whatChanges(modelOf(form), versionModel(form, one.content), lists) : [];
  return (
    <Modal open onClose={onClose} title="History" description={!versions ? "Who changed this form." : changes ? "The versions of this form, and who changed it." : "The versions of this form that were live."} icon="History" size="6xl" className="flex max-h-[90dvh] flex-col">
      <div className="@container min-h-0 flex-1 overflow-y-auto p-4" data-forms-history="">
        {versions && changes ? (
          <div className="mb-3">
            <ModeSwitch<"versions" | "changes">
              modes={[
                { id: "versions", icon: "History", label: "Versions" },
                { id: "changes", icon: "Users", label: "Other changes" },
              ]}
              mode={side}
              onPick={setSide}
              label="What to show"
            />
          </div>
        ) : null}
        {error && side === "versions" ? (
          <div className="mb-3 flex flex-wrap items-center gap-3" role="alert">
            <p className="text-sm text-destructive">{error}</p>
            {!all || (picked !== null && !one) ? (
              <Button variant="secondary" size="sm" onClick={() => {
                if (all) return pick(picked);
                setError(null);
                setAttempt((n) => n + 1);
              }}>
                Try again
              </Button>
            ) : null}
          </div>
        ) : null}
        {side === "changes" ? (
          <ChangesOfOne
            of={{ area: "form", entity: form.id }}
            version={`${form.version}:${form.status}:${form.pending_at ?? ""}`}
            shown={{
              title: versions ? "Other changes" : "Changes",
              note: versions ? `${CHANGES_NOTE} ${IN_VERSIONS}` : CHANGES_NOTE,
              empty: versions ? `No other change yet. ${IN_VERSIONS}` : "No change yet.",
              screen: "Form editor",
              hide: (r) => isVersion(r, all ?? []),
            }}
          />
        ) : !all ? (
          error ? null : (
            <div className="space-y-2" role="status" aria-label="Loading the history">
              <Skeleton className="h-14 w-full" />
              <Skeleton className="h-14 w-full" />
            </div>
          )
        ) : all.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">{NO_VERSIONS}</p>
        ) : (
          <div className="grid grid-cols-[minmax(0,1fr)] gap-4 @3xl:grid-cols-[18rem_minmax(0,1fr)]">
            <ul className={`divide-y divide-border self-start overflow-hidden rounded-lg border border-border ${picked === null ? "" : "hidden @3xl:block"}`} aria-label="The versions, the newest first">
              {all.map((v) => (
                <li key={v.number}>
                  <button
                    type="button"
                    data-forms-version={v.number}
                    aria-current={v.number === picked ? true : undefined}
                    onClick={() => pick(v.number)}
                    className={`block w-full space-y-0.5 px-3 py-2.5 text-left hover:bg-secondary/60 ${v.number === picked ? "bg-secondary" : ""}`}
                  >
                    <span className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">
                      {whenWords(v.at)}
                      {v.live ? <StatusChip accent={accentForHue("green")} label={form.status === "paused" ? "Now" : "Live now"} /> : null}
                    </span>
                    <span className="block break-words text-xs text-muted-foreground">{versionWords(v, lists)}</span>
                  </button>
                </li>
              ))}
            </ul>
            {picked === null ? (
              <p className="hidden self-center text-center text-sm text-muted-foreground @3xl:block">Pick a version to see its page.</p>
            ) : (
              <div className="min-w-0 space-y-3" data-forms-version-page={picked}>
                <div className="@3xl:hidden">
                  <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => pick(null)}>
                    All versions
                  </Button>
                </div>
                {one && row ? (
                  <>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                      <h3 className="min-w-0 flex-1 basis-40 text-sm font-semibold text-foreground">{whenWords(row.at)}</h3>
                      {canGoBack && !(row.live && !unpublished) ? (
                        <Button variant="primary" size="sm" icon="RotateCcw" loading={busy} onClick={() => (unpublished ? setAsking(true) : void goBack())}>
                          Go back to this
                        </Button>
                      ) : null}
                    </div>
                    {row.live && back.length === 0 ? (
                      <p className="text-xs text-muted-foreground">This is the form that is live now.</p>
                    ) : (
                      <div className="space-y-1.5">
                        <p className="text-xs text-muted-foreground">
                          {canGoBack ? "What goes back. Visitors see nothing until you press Update." : "What is different from the form of now."}
                        </p>
                        <ChangeList changes={back} label="What goes back" />
                      </div>
                    )}
                    {one.missing_pictures.length > 0 ? (
                      <p className="text-xs text-destructive">
                        {one.missing_pictures.length === 1 ? "1 picture of this version is gone." : `${one.missing_pictures.length} pictures of this version are gone.`} Choose another one before you update.
                      </p>
                    ) : null}
                    <FormPreview form={versionModel(form, one.content)} landing={!!one.content.landing} />
                  </>
                ) : error ? null : (
                  <Skeleton className="h-64 w-full" />
                )}
              </div>
            )}
          </div>
        )}
      </div>
      <ConfirmDialog
        open={asking}
        title="Go back to this version?"
        body={`${REPLACES} The live form does not change until you press Update.`}
        confirmLabel="Go back to this"
        confirmVariant="primary"
        icon="RotateCcw"
        onConfirm={() => void goBack()}
        onCancel={() => setAsking(false)}
      />
    </Modal>
  );
}
