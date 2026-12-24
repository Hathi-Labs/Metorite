import { type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Icon, Input, Label, Textarea,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { MAX_FILES, proofNames, type EditForm, type FileItem } from "./data";
import { dayText, isDay } from "./shipping";

/** One labelled field with its error under it, linked for a screen reader. */
export function Field(props: { id: string; label: string; error?: string; children: ReactNode; hint?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={props.id}>{props.label}</Label>
      {props.children}
      {props.error ? (
        <p id={[props.id, "error"].join("-")} className="text-xs text-destructive">{props.error}</p>
      ) : props.hint ? (
        <p className="text-xs text-muted-foreground">{props.hint}</p>
      ) : null}
    </div>
  );
}

export const errorProps = (id: string, error?: string) =>
  error ? { "aria-invalid": true as const, "aria-describedby": [id, "error"].join("-") } : {};

/** The types of a file that the store takes on a shipment: a photo or a PDF. The store refuses each other type. */
export const FILE_TYPES = "image/*,.pdf";

/** The words of a page that cannot take a file: the door has no picker. */
const NO_FILES_HERE = "This page cannot attach a file here. File uploads are off for this workspace, or this is a test view of the app.";

/** The field that a pick fills. */
export type PickField = "files" | "proof";

/** The file pick of the screen. The screen owns it, so a late file reaches only the shipment that was open at the click. */
export interface Pick {
  door: StudioDataDoor;
  /** The field that waits for a file, or null. */
  picking: PickField | null;
  /** The words of the last pick that failed, with its field. */
  pickError: { field: PickField; text: string } | null;
  onPick: (field: PickField) => void;
  onSkipPick: () => void;
}

function FileLine({ file, name, onRemove }: { file: FileItem; name: string; onRemove: () => void }) {
  return (
    <li className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
      <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm text-foreground">{file.name || name}</span>
        <span className="truncate text-xs text-muted-foreground">
          {!file.name ? "Saved" : file.id ? "Not saved yet" : "The preview keeps this file on this screen only. It is not saved."}
        </span>
      </span>
      <Button variant="ghost" size="sm" onClick={onRemove} aria-label={["Remove", name.toLowerCase()].join(" ")}>Remove</Button>
    </li>
  );
}

/** The files of one field, with the button that adds one. "Skip this file" ends the wait of its own pick. */
export function FileList(props: Pick & { field: PickField; label: string; one: string; add: string; files: readonly FileItem[]; none: string; onRemove: (key: string) => void;
  /** The other files of the field, which this list does not show. They count for the limit. */
  others?: number;
  /** The name of each file, for a list that does not count them all in one row. */
  names?: readonly string[] }) {
  const { field, files, picking } = props;
  const mine = picking === field;
  const canPick = typeof props.door.pickFile === "function";
  const full = files.length + (props.others ?? 0) >= MAX_FILES;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-medium text-foreground">{props.label}</p>
      {files.length ? (
        <ul className="flex flex-col gap-2" aria-label={props.label}>
          {files.map((f, i) => <FileLine key={f.key} file={f} name={props.names?.[i] ?? [props.one, i + 1].join(" ")} onRemove={() => props.onRemove(f.key)} />)}
        </ul>
      ) : <p className="text-sm text-muted-foreground">{props.none}</p>}
      {canPick ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" icon="Paperclip" loading={mine} disabled={!!picking || full} onClick={() => props.onPick(field)}>{props.add}</Button>
          {mine ? <Button variant="ghost" size="sm" onClick={props.onSkipPick}>Skip this file</Button> : null}
          {mine ? <span className="text-xs text-muted-foreground">You can save when the file is here, or skip it.</span> : null}
        </div>
      ) : <p className="text-xs text-muted-foreground">{NO_FILES_HERE}</p>}
      {full ? <p className="text-xs text-muted-foreground">{["This list holds at most", MAX_FILES, props.others ? "files, with the ones of an earlier delivery." : "files."].join(" ")}</p> : null}
      {props.pickError?.field === field ? <p role="alert" className="text-xs text-destructive">{props.pickError.text}</p> : null}
    </div>
  );
}

interface EditorProps extends Pick {
  form: EditForm;
  /** True for a new shipment that copies a sample: the editor says what the copy took. */
  copied: boolean;
  /** The ids of the proof files of an earlier delivery. */
  earlierProof: readonly string[];
  /** The due day of a saved shipment, or "". Null for a new one. The editor shows it, and it never changes it. */
  due: string | null;
  /** The day of today, as `2026-12-21`. */
  today: string;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  /** One change of the form. It gets the newest form. */
  onChange: (change: (form: EditForm) => EditForm) => void;
}

type TextKey = "reference" | "customer" | "carrier" | "tracking" | "origin" | "destination" | "packages" | "weight" | "due";

/** The editor of one shipment: what it is, where it goes, when it is due, and its documents. */
export function ShipEditor(props: EditorProps) {
  const { form, copied, today, problems, busy, onChange } = props;
  const text = (key: TextKey, label: string, more: { hint?: string; placeholder?: string; mode?: "decimal" | "numeric"; type?: string } = {}) => {
    const id = ["s", key].join("-");
    return (
      <Field id={id} label={label} error={problems[key]} hint={more.hint}>
        <Input id={id} type={more.type} value={form[key]} placeholder={more.placeholder} autoComplete="off" inputMode={more.mode}
          onChange={(e) => { const { value } = e.target; onChange((f) => ({ ...f, [key]: value })); }} {...errorProps(id, problems[key])} />
      </Field>
    );
  };
  const drop = (field: PickField) => (key: string) => onChange((f) => ({ ...f, [field]: (f[field] ?? []).filter((x) => x.key !== key) }));
  const { proof } = form;
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {copied ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>A new shipment from a sample</AlertTitle>
            <AlertDescription>It takes the route, the packages and the weight of the sample. Enter your own reference, customer and due date, then book it.</AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>The shipment</CardTitle>
          <CardDescription>Use the reference that stands on the order or on the label, so a scan finds it.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          {text("reference", "Reference", { placeholder: "SO-2041", hint: "The app saves it in capital letters. Each reference belongs to one shipment." })}
          {text("customer", "Customer", { placeholder: "Company or person" })}
          {text("origin", "From", { placeholder: "Pune" })}
          {text("destination", "To", { placeholder: "Nagpur" })}
          {props.due === null ? text("due", "Due on", { type: "date", hint: isDay(form.due) && form.due < today ? "This day is past, so the shipment shows as late." : "The day that you promised to the customer." }) : null}
          {text("packages", "Packages", { mode: "numeric", placeholder: "3" })}
          {props.due === null ? null : (
            <p className="text-xs text-muted-foreground @[44rem]:col-span-2">
              {[props.due ? ["It is due on ", dayText(props.due), "."].join("") : "It has no due date.", "Update changes the day, on the page of the shipment, so the history keeps the old one."].join(" ")}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>The carrier</CardTitle>
          <CardDescription>You can fill this in later, when the carrier gives you the number.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          {text("carrier", "Carrier", { placeholder: "Company name", hint: "Optional." })}
          {text("tracking", "Tracking number", { placeholder: "BWC778120", hint: "Optional. A scan of it opens the shipment." })}
          {text("weight", "Weight in kg", { mode: "decimal", placeholder: "42.5", hint: "Optional. The weight of all packages together." })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Notes and documents</CardTitle>
          <CardDescription>For your team only. The text for the customer never holds them. A photo loses its location when it uploads.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Field id="s-notes" label="Notes" error={problems.notes} hint="Optional. Such as the gate, or the person to call.">
            <Textarea id="s-notes" rows={3} value={form.notes} onChange={(e) => { const { value } = e.target; onChange((f) => ({ ...f, notes: value })); }} {...errorProps("s-notes", problems.notes)} />
          </Field>
          {proof ? (
            <FileList {...props} field="proof" label="Proof of delivery" one="Proof" add="Add a proof" files={proof}
              none="No proof yet. Add a photo or the signed paper." onRemove={drop("proof")}
              names={proofNames({ stage: "delivered", proof, earlierProof: props.earlierProof })} />
          ) : null}
          <FileList {...props} field="files" label="Documents" one="Document" add="Add a document" files={form.files}
            none="No document yet. Add the bill, the packing list or a photo." onRemove={drop("files")} />
        </CardContent>
      </Card>
    </fieldset>
  );
}
