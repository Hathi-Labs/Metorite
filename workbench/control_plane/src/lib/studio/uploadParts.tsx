"use client";

/**
 * The parts that both halves of the upload panel draw: "Make a new app" (`BuildAppDialog.tsx`) and
 * "Replace an app" (`ReplaceAppPart.tsx`). The words are in `folderUpload.ts`.
 */
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { CHECK_WORDS, checkView, problemLine, type FolderCheck, type UploadRefusal } from "./folderUpload";

export function CheckResult({ check }: { check: FolderCheck }) {
  const view = checkView(check);
  return (
    <div className="flex flex-col gap-2" data-upload-check={check.ok ? "ok" : "problems"}>
      {check.ok ? (
        <p className="flex items-center gap-1.5 text-sm text-foreground">
          <Icon name="CircleCheck" size={14} className="text-success" /> The folder passed the check. Name the app, then save it.
        </p>
      ) : (
        <Problems lead="The folder has problems. Fix each one in your folder, then choose the zip again. Nothing was saved."
          problems={view.problems}>
          {view.notApp.length > 0 && (
            <div className="flex flex-col gap-1 text-xs text-foreground" data-upload-not-app="">
              {view.wholeKit && <p className="break-words" data-upload-whole-kit="">{CHECK_WORDS.wholeKit}</p>}
              <span>{CHECK_WORDS.notApp}</span>
              <ul className="max-h-40 list-disc overflow-y-auto pl-5">
                {view.notApp.map((p) => <li key={p} className="break-all">{p}</li>)}
              </ul>
            </div>
          )}
        </Problems>
      )}
      {view.kept.length > 0 && (
        <div className="text-xs text-muted-foreground" data-upload-other="">
          <span>{CHECK_WORDS.kept}</span>
          <ul className="mt-0.5 list-disc pl-5">
            {view.kept.map((p) => <li key={p} className="break-all">{p}</li>)}
          </ul>
        </div>
      )}
      {check.recordActions.added.length > 0 && (
        <p className="break-words text-xs text-muted-foreground" data-upload-record="">
          {`Studio adds ${check.recordActions.added.length === 1 ? "1 record action" : `${check.recordActions.added.length} record actions`}: ${check.recordActions.added.join(", ")}.`}
        </p>
      )}
    </div>
  );
}

function Problems({ lead, problems, children }: { lead: string; problems: string[]; children?: ReactNode }) {
  return (
    <div role="alert" className="flex flex-col gap-1 rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2" data-upload-problems="">
      <p className="text-sm text-destructive">{lead}</p>
      {problems.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-foreground">
          {problems.map((p, i) => <li key={`${i}:${p}`} className="break-words">{p}</li>)}
        </ul>
      )}
      {children}
    </div>
  );
}

export function AnswerResult({ refusal, onOpen }: { refusal: UploadRefusal; onOpen: (id: string) => void }) {
  if (refusal.kind === "problems") {
    return <Problems lead={refusal.message} problems={refusal.problems.map(problemLine)} />;
  }
  return (
    <div role="alert" className="flex flex-col gap-1 text-sm text-destructive" data-upload-answer={refusal.kind}>
      <p className="break-words">{refusal.message}</p>
      {refusal.kind === "package-exists" && refusal.packageId && (
        <div>
          <Button variant="secondary" size="sm" onClick={() => onOpen(refusal.packageId!)}>Open the draft that you have</Button>
        </div>
      )}
    </div>
  );
}
