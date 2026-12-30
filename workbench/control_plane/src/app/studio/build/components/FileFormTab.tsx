"use client";

/**
 * One form tab of the one Studio IDE (ONE-4, `ai_studio.md` §6.3). Dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`:
 * only the flag-on page draws it.
 *
 * Interaction: the member clicks an object, a view or a page in the Files pane. A tab opens with the
 * switch "Visual | Code". Visual is the form of the old Data, Views or Pages tab, for this part. Code
 * is the JSON of this part. An edit on either side changes the one working copy, and the bar above
 * says "Unsaved changes" with Save and Revert. A text that does not parse, or that changes the name of
 * the part, is held by the editor as a fault (`hold`). It shows with its line on every return to the
 * Code side, the forms lock, a save is refused, and Revert drops it. While one part holds a fault, the
 * Code side of each other part is read only, so no edit there drops the held text.
 *
 * The tab edits nothing by itself. The forms call `draftEdit.ts` and the code side calls
 * `fileForms.ts`. The page passes the edit and the Code action of the one editor (`useDraftEditor.ts`).
 */
import { useState } from "react";

import CodeEditor from "@/components/CodeEditor";
import { EmptyState } from "@/components/EmptyState";
import Tabs from "@/components/Tabs";
import type { LiveObject } from "@/lib/studio/draftEdit";
import type { JsonFault } from "@/lib/studio/draftSave";
import { partCode, partKey, partText, type FormPart, type FormSide } from "@/lib/studio/fileForms";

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
  /** A code text that the draft cannot take: the editor holds it as a fault of this part. */
  onHold: (text: string, fault: JsonFault) => void;
  /** The text that the editor holds for THIS part, with its fault. Null when this part holds none. */
  held: { text: string; fault: JsonFault } | null;
  /** Another part holds a fault, so the Code side of this part is read only. */
  otherHeld: boolean;
  onSave: () => void;
  /** The forms take no edit: a code text does not parse, or a save is in flight. */
  locked: boolean;
  saving: boolean;
  live: readonly LiveObject[];
  /** STU-MCP S3h: a publish changes a live field in place. */
  liveEdits?: boolean;
  /** The Data form picks another object: open the form of that object. */
  onObject: (name: string) => void;
}

/** A text that the member typed and that the draft took, and the part text that it gives. */
interface Typed {
  text: string;
  /** The part text of the draft that this text gives. The typed text shows while the draft still gives it, so the cursor holds still. */
  from: string | null;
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

function Visual({ part, manifest, onChange, locked, live, liveEdits, onObject }: FileFormTabProps) {
  if (part.kind === "object") {
    return <DataTab manifest={manifest} object={part.name} onObject={onObject} onChange={onChange} live={live} liveEdits={liveEdits} locked={locked} />;
  }
  if (part.kind === "view") return <ViewsTab manifest={manifest} onChange={onChange} locked={locked} only={part.name} />;
  return <PagesTab manifest={manifest} onChange={onChange} locked={locked} focusPage={part.name} only={part.name} />;
}

function PartCode({ part, manifest, onCode, onHold, onSave, saving, held, otherHeld }: FileFormTabProps) {
  const shown = partText(manifest, part);
  const [typed, setTyped] = useState<Typed | null>(null);
  // A held text comes from the editor, so it shows on every remount and leaves with Revert.
  const value = held ? held.text : typed !== null && typed.from === shown ? typed.text : shown ?? "";

  const type = (text: string) => {
    const r = partCode(manifest, part, text);
    if (r.kind === "draft") {
      setTyped({ text, from: partText(r.manifest, part) });
      onCode(r.text);
    } else {
      onHold(r.text, r.fault);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1" data-code-editor>
        <CodeEditor path={`form/${part.kind}/${part.name}.json`} language="json" value={value} readOnly={saving || otherHeld} onChange={type} onSave={onSave} />
      </div>
      {held ? (
        <p role="alert" data-json-fault={held.fault.line} className="border-t border-border bg-destructive/5 px-3 py-1.5 text-xs text-destructive">
          {held.fault.message}
        </p>
      ) : null}
    </div>
  );
}
