import { type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Icon, Input, Label, Select, SelectContent,
  SelectItem, SelectTrigger, SelectValue, Textarea,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { MAX_FILES, type EditForm, type FileItem } from "./data";
import { UNITS, quantityText, unitOf, type Unit } from "./parts";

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

/** The types of a file that the store takes on a part: a photo or a PDF. The store refuses each other type. */
export const FILE_TYPES = "image/*,.pdf";
/** The types of the photo of a part. */
export const PHOTO_TYPES = "image/*";

/** The words of a page that cannot take a file: the door has no picker. */
const NO_FILES_HERE = "This page cannot attach a file here. File uploads are off for this workspace, or this is a test view of the app.";

/** The field that a pick fills. */
export type PickField = "photo" | "files";

/** The file pick of the screen. The screen owns it, so a late file reaches only the part that was open at the click. */
export interface Pick {
  door: StudioDataDoor;
  /** The field that waits for a file, or null. */
  picking: PickField | null;
  pickError: string | null;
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

/** The button of one file field. "Skip this file" ends the wait of its own pick. */
function PickButton(props: Pick & { field: PickField; label: string; off: boolean }) {
  const mine = props.picking === props.field;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="secondary" size="sm" icon="Paperclip" loading={mine} disabled={!!props.picking || props.off} onClick={() => props.onPick(props.field)}>
        {props.label}
      </Button>
      {mine ? <Button variant="ghost" size="sm" onClick={props.onSkipPick}>Skip this file</Button> : null}
      {mine ? <span className="text-xs text-muted-foreground">You can save when the file is here, or skip it.</span> : null}
    </div>
  );
}

/** The photo and the files of the part. */
function FilesEditor(props: Pick & { form: EditForm; onChange: (change: (form: EditForm) => EditForm) => void }) {
  const { door, form, pickError, onChange } = props;
  const canPick = typeof door.pickFile === "function";
  return (
    <Card>
      <CardHeader>
        <CardTitle>Photo and files</CardTitle>
        <CardDescription>A photo helps a member take the right part. Files hold a data sheet or a bill. A photo loses its location when it uploads.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium text-foreground">Photo</p>
          {form.photo ? (
            <ul aria-label="Photo"><FileLine file={form.photo} name="Photo" onRemove={() => onChange((f) => ({ ...f, photo: null }))} /></ul>
          ) : <p className="text-sm text-muted-foreground">No photo yet.</p>}
          {canPick ? <PickButton {...props} field="photo" label={form.photo ? "Change the photo" : "Add a photo"} off={false} /> : null}
        </div>
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium text-foreground">Files</p>
          {form.files.length ? (
            <ul className="flex flex-col gap-2" aria-label="Files">
              {form.files.map((f, i) => (
                <FileLine key={f.key} file={f} name={["File", i + 1].join(" ")} onRemove={() => onChange((x) => ({ ...x, files: x.files.filter((y) => y.key !== f.key) }))} />
              ))}
            </ul>
          ) : <p className="text-sm text-muted-foreground">No file yet.</p>}
          {canPick ? <PickButton {...props} field="files" label="Add a file" off={form.files.length >= MAX_FILES} /> : null}
          {form.files.length >= MAX_FILES ? <p className="text-xs text-muted-foreground">{["A part holds at most", MAX_FILES, "files."].join(" ")}</p> : null}
        </div>
        {pickError ? <p role="alert" className="text-xs text-destructive">{pickError}</p> : null}
        {canPick ? null : <p className="text-xs text-muted-foreground">{NO_FILES_HERE}</p>}
      </CardContent>
    </Card>
  );
}

interface EditorProps extends Pick {
  form: EditForm;
  /** True for a new part that copies a sample: the editor says what the copy took. */
  copied: boolean;
  /** The stock of a saved part. The editor shows it, and it never changes it. */
  onHand: number;
  savedUnit: Unit;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  /** One change of the form. It gets the newest form. */
  onChange: (change: (form: EditForm) => EditForm) => void;
}

/** The editor of one part: what it is, where it lies, when to order it, and its files. */
export function PartEditor(props: EditorProps) {
  const { form, copied, problems, busy, onChange } = props;
  const set = <K extends keyof EditForm>(key: K, value: EditForm[K]) => onChange((f) => ({ ...f, [key]: value }));
  const unit = unitOf(form.unit);
  const text = (key: "number" | "name" | "bin" | "supplier" | "unitCost" | "reorderAt" | "orderQty" | "startStock", label: string, more: { hint?: string; placeholder?: string; decimal?: boolean } = {}) => {
    const id = ["p", key].join("-");
    return (
      <Field id={id} label={label} error={problems[key]} hint={more.hint}>
        <Input id={id} value={form[key]} placeholder={more.placeholder} autoComplete="off" inputMode={more.decimal ? "decimal" : undefined}
          onChange={(e) => set(key, e.target.value)} {...errorProps(id, problems[key])} />
      </Field>
    );
  };
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {copied ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>A new part from a sample</AlertTitle>
            <AlertDescription>
              It takes the number, the name, the bin, the unit and the quantities of the sample. It takes no supplier, no cost and no stock,
              because those are made up. Enter your own, then add the part.
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>The part</CardTitle>
          <CardDescription>Use the number that stands on the part or on its label, so a scan finds it.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          {text("number", "Part number", { placeholder: "BRG-6204", hint: "The app saves it in capital letters. Each number belongs to one part." })}
          {text("name", "Name", { placeholder: "Ball bearing 6204" })}
          {text("bin", "Bin", { placeholder: "A1-03", hint: "Optional. The shelf or the box where it lies." })}
          {text("supplier", "Supplier", { placeholder: "Company name", hint: "Optional. The reorder list groups by supplier." })}
          <Field id="p-unit" label="Unit" error={problems.unit} hint={unit.whole ? ["A", unit.one, "is whole, with no decimals."].join(" ") : "Quantities take up to 3 decimals."}>
            <Select value={form.unit} onValueChange={(v) => set("unit", v as Unit)}>
              <SelectTrigger aria-label="Unit"><SelectValue /></SelectTrigger>
              <SelectContent>
                {UNITS.map((u) => <SelectItem key={u.id} value={u.id}>{u.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          {text("unitCost", ["Cost of one", unit.one, "in rupees"].join(" "), { placeholder: "185", decimal: true, hint: "Optional. It gives the value of the stock and the cost of an order." })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Stock and order</CardTitle>
          <CardDescription>The part is low when its stock is at or under the reorder level.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          {text("reorderAt", "Reorder at", { placeholder: "6", decimal: true, hint: "Optional. With none, the part is never low." })}
          {text("orderQty", "Usual quantity to order", { placeholder: "20", decimal: true, hint: "Optional. The reorder list starts with it." })}
          {form.id ? (
            <p className="text-xs text-muted-foreground @[44rem]:col-span-2">
              {["The stock is", [quantityText(props.onHand, props.savedUnit), "."].join(""), "Receive, Use and Count change it, on the page of the part, so the history stays right."].join(" ")}
            </p>
          ) : text("startStock", "Stock now", { placeholder: "0", decimal: true, hint: "Optional. It writes the first line of the history. After that, Receive, Use and Count change the stock." })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Notes</CardTitle>
          <CardDescription>What the team must know, such as the machines that it fits.</CardDescription>
        </CardHeader>
        <CardContent>
          <Field id="p-notes" label="Notes" error={problems.notes} hint="Optional.">
            <Textarea id="p-notes" rows={3} value={form.notes} onChange={(e) => set("notes", e.target.value)} {...errorProps("p-notes", problems.notes)} />
          </Field>
        </CardContent>
      </Card>

      <FilesEditor {...props} />
    </fieldset>
  );
}
