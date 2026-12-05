"use client";

/**
 * One form tab of the one Studio IDE (ONE-4, `ai_studio.md` §6.3). Dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`:
 * only the flag-on page draws it.
 *
 * Interaction: the member clicks an object, a view or a page in the Files pane. A tab opens with the
 * switch "Visual | Code". Visual is the form of the old Data, Views or Pages tab, for this part. Code
 * is the JSON of this part. An edit on either side changes the one working copy, and the bar above
 * says "Unsaved changes" with Save and Revert. A text that does not parse shows its line, locks the
 * forms and refuses the save. A text that changes the name of the part is refused with one sentence.
 *
 * The tab edits nothing by itself. The forms call `draftEdit.ts` and the code side calls
 * `fileForms.ts`. The page passes the edit and the Code action of the one editor (`useDraftEditor.ts`).
 */
import { useEffect, useState } from "react";

import CodeEditor from "@/components/CodeEditor";
import { EmptyState } from "@/components/EmptyState";
import Tabs from "@/components/Tabs";
import type { LiveObject } from "@/lib/studio/draftEdit";
import type { JsonFault } from "@/lib/studio/draftSave";
import { partCode, partKey, partText, type FormPart, type FormSide } from "@/lib/studio/fileForms";
import { usePendingText } from "@/lib/studio/pendingText";

import DataTab from "./DataTab";
import PagesTab from "./PagesTab";
import ViewsTab from "./ViewsTab";

const SIDES = [
  { id: "visual", label: "Visual", icon: "PanelsTopLeft" },
  { id: "code", label: "Code", icon: "Code" },
];

export interface FileFormTabProps {
  part: FormPart;
  side: FormSide;
  onSide: (side: FormSide) => void;
  /** The manifest that the forms draw: the working copy, else the stored draft. */
  manifest: unknown;
  /** A form edit: the new manifest. */
  onChange: (manifest: unknown) => void;
  /** A code edit: the text for the Code action of the one editor. */
  onCode: (text: string) => void;
  onSave: () => void;
  /** The forms take no edit: a code text does not parse, or a save is in flight. */
  locked: boolean;
  saving: boolean;
  fault: JsonFault | null;
  live: readonly LiveObject[];
  /** The Data form picks another object: open the form of that object. */
  onObject: (name: string) => void;
}

/** What the member typed on the code side, and the part text that it stands for. */
interface Typed {
  text: string;
  /** The part text of the draft that this text gives. The typed text shows while the draft still gives it. */
  from: string | null;
  kind: "draft" | "broken" | "refused";
  message?: string;
}

export default function FileFormTab(props: FileFormTabProps) {
  const { part, side, onSide, manifest } = props;
  const missing = partText(manifest, part) === null;
  return (
    <div className="flex h-full min-h-64 flex-col" data-file-form={partKey(part)}>
      <div className="border-b border-border px-3 py-1.5">
        <Tabs tabs={SIDES} activeTab={side} onTabChange={(id) => onSide(id === "code" ? "code" : "visual")} variant="segmented" chrome="inline" />
      </div>
      {missing ? (
        <EmptyState icon="FileX" message={`The draft no longer holds the ${part.kind} "${part.name}".`}
          hint="Close this tab, then open a part in the Files pane." />
      ) : side === "code" ? (
        <PartCode key={partKey(part)} {...props} />
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <Visual {...props} />
        </div>
      )}
    </div>
  );
}

function Visual({ part, manifest, onChange, locked, live, onObject }: FileFormTabProps) {
  if (part.kind === "object") {
    return <DataTab manifest={manifest} object={part.name} onObject={onObject} onChange={onChange} live={live} locked={locked} />;
  }
  if (part.kind === "view") return <ViewsTab manifest={manifest} onChange={onChange} locked={locked} only={part.name} />;
  return <PagesTab manifest={manifest} onChange={onChange} locked={locked} focusPage={part.name} />;
}

function PartCode({ part, manifest, onCode, onSave, saving, fault }: FileFormTabProps) {
  const shown = partText(manifest, part);
  const [typed, setTyped] = useState<Typed | null>(null);
  // The typed text shows while the draft still gives it. A text that does not parse shows while the
  // editor holds its fault, so Revert brings back the draft.
  const keep = typed !== null && typed.from === shown && (typed.kind !== "broken" || fault !== null);
  const value = keep ? typed.text : shown ?? "";
  const refusal = keep && typed.kind === "refused" ? typed.message ?? null : null;
  const faultLine = keep && typed.kind === "broken" ? fault : null;

  // A refused text is in no draft. It counts as unsaved text, so the bar and the leave guard see it.
  const report = usePendingText();
  useEffect(() => {
    if (!refusal || !report) return;
    report(1);
    return () => report(-1);
  }, [refusal, report]);

  const type = (text: string) => {
    const r = partCode(manifest, part, text);
    if (r.kind === "draft") {
      setTyped({ text, from: partText(r.manifest, part), kind: "draft" });
      onCode(r.text);
    } else if (r.kind === "broken") {
      setTyped({ text, from: shown, kind: "broken" });
      onCode(r.text);
    } else {
      setTyped({ text, from: shown, kind: "refused", message: r.message });
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1" data-code-editor>
        <CodeEditor path={`form/${part.kind}/${part.name}.json`} language="json" value={value} readOnly={saving} onChange={type} onSave={onSave} />
      </div>
      {faultLine ? (
        <p role="alert" data-json-fault={faultLine.line} className="border-t border-border bg-destructive/5 px-3 py-1.5 text-xs text-destructive">
          {faultLine.message}
        </p>
      ) : null}
      {refusal ? (
        <p role="alert" data-part-refused className="border-t border-border bg-destructive/5 px-3 py-1.5 text-xs text-destructive">
          {refusal}
        </p>
      ) : null}
    </div>
  );
}
