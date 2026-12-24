import { useEffect, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView,
  Icon, Label, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Separator, Tabs, Textarea,
} from "@cc/ui/blocks";
import type { PickedFile, StudioDataDoor } from "@cc/ui/blocks";

import { MAX_FILES, filesValue, isMine, newKey, replyProblem, type FileItem, type Person, type TicketForm } from "./data";
import { OwnerPicker, plural } from "./editor";
import {
  KINDS, PRIORITIES, STATUSES, channelLabel, dueText, isOverdue, kindOf, priorityOf, statusOf, whenText,
  type Priority, type ReplyKind, type TicketStatus,
} from "./desk";

/** The types of a file that the store takes on a ticket: a photo or a PDF. The store refuses each other type. */
export const FILE_TYPES = "image/*,.pdf";

/** The words of a page that cannot take a file: the door has no picker. */
export const NO_FILES_HERE = "This page cannot attach a file here. File uploads are off for this workspace, or this is a test view of the app.";

/** The words where a member writes a reply: the app sends nothing. */
export const NO_MAIL =
  "This app sends no mail and no message. Send your reply from the mail or the WhatsApp of the team first, then add it here, so the team sees what the customer was told.";

interface ViewProps {
  form: TicketForm;
  sample: boolean;
  now: number;
  door: StudioDataDoor;
  me: { name: string; email: string };
  choices: readonly Person[];
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  /** Why the viewer may not write, or null. A viewer with no email writes nothing. */
  block: string | null;
  /** Changes after each write and each fresh read, so the reply box starts empty. */
  version: number;
  onOwner: (p: Person | null) => void;
  onPriority: (p: Priority) => void;
  onStatus: (s: TicketStatus) => void;
  onReply: (kind: ReplyKind, body: string, added: FileItem[]) => void;
  /** Says whether the reply box holds typed text or an attached file, so the page asks before it drops them. */
  onDraft: (drafting: boolean) => void;
}

/** The page of one ticket: what was asked, who works it, the replies and notes, and the files. */
export function TicketView(props: ViewProps) {
  const { form, now } = props;
  const status = statusOf(form.status);
  const priority = priorityOf(form.priority);
  const late = isOverdue(form, now);
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>{form.subject || "No subject yet"}</CardTitle>
              <CardDescription className="mt-1">
                {[form.number, form.customer, channelLabel(form.channel)].filter(Boolean).join(" · ")}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {props.sample ? <Badge variant="outline">Sample</Badge> : null}
              <Badge variant={priority.badge}>{priority.label}</Badge>
              <Badge variant={status.badge}>{status.label}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-3 text-sm @[32rem]:grid-cols-2 @[56rem]:grid-cols-4">
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">Contact</dt>
              <dd className="break-words text-foreground">{form.contactEmail || "No email"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Due</dt>
              <dd className={late ? "font-medium text-destructive" : "text-foreground"}>{dueText(form, now)}</dd>
              {form.due ? <dd className="text-xs text-muted-foreground">{whenText(form.due)}</dd> : null}
            </div>
            <div className="min-w-0">
              <dt className="text-xs text-muted-foreground">Owner</dt>
              <dd className="break-words text-foreground">{form.owner ? form.ownerName || form.owner : "Nobody yet"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Opened</dt>
              <dd className="text-foreground">{whenText(form.openedAt) || "Not saved yet"}</dd>
              {form.openedBy ? <dd className="text-xs text-muted-foreground">{["by", form.openedBy].join(" ")}</dd> : null}
            </div>
          </dl>
        </CardContent>
      </Card>

      <WorkCard {...props} />

      {form.description ? (
        <Card>
          <CardHeader>
            <CardTitle>What the customer asked</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="whitespace-pre-line break-words text-sm text-foreground">{form.description}</p>
          </CardContent>
        </Card>
      ) : null}

      <Conversation {...props} />

      <FilesCard {...props} />
    </div>
  );
}

/** The one-step changes: the owner, the priority and the status. Each change is one write, and saves at once. */
function WorkCard(props: ViewProps) {
  const { form, busy, canWrite, block, me, choices } = props;
  const off = busy || !canWrite || !!block;
  const mine = isMine(form, me);
  return (
    <Card role="region" aria-label="Work the ticket">
      <CardHeader>
        <CardTitle>Work the ticket</CardTitle>
        <CardDescription>
          {props.sample
            ? "Change the owner, the priority or the status. On a sample, the change shows on this page only."
            : "Each change saves at once, as one change that you approve."}
        </CardDescription>
      </CardHeader>
      {block ? (
        <CardContent>
          <p className="flex items-start gap-2 text-sm text-muted-foreground">
            <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
            <span>{block}</span>
          </p>
        </CardContent>
      ) : null}
      <CardContent className="grid gap-4 @[48rem]:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label>Owner</Label>
            {!mine && me.email ? (
              <Button variant="text" size="sm" disabled={off} onClick={() => props.onOwner({ email: me.email, name: me.name || me.email })}>Assign to me</Button>
            ) : null}
          </div>
          <OwnerPicker id="w-owner-email" value={form.owner} valueName={form.ownerName} choices={choices} disabled={off}
            pickLabel="Make the owner" onPick={props.onOwner} />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label>Priority</Label>
          <Select value={form.priority} disabled={off} onValueChange={(v) => props.onPriority(v as Priority)}>
            <SelectTrigger aria-label="Priority"><SelectValue /></SelectTrigger>
            <SelectContent>
              {PRIORITIES.map((p) => <SelectItem key={p.id} value={p.id}>{p.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label>Status</Label>
          <Select value={form.status} disabled={off} onValueChange={(v) => props.onStatus(v as TicketStatus)}>
            <SelectTrigger aria-label="Status"><SelectValue /></SelectTrigger>
            <SelectContent>
              {STATUSES.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </CardContent>
    </Card>
  );
}

/** The replies, the notes and the messages of the customer, oldest first, and the box to add one. */
function Conversation(props: ViewProps) {
  const { form } = props;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Replies and notes</CardTitle>
        <CardDescription>
          {form.replies.length ? plural(form.replies.length, "entry", "entries") + ", oldest first." : "Nothing is written on this ticket yet."}
        </CardDescription>
      </CardHeader>
      {form.replies.length ? (
        <CardContent>
          <ol className="flex flex-col gap-3" aria-label="Replies and notes">
            {form.replies.map((r) => {
              const kind = kindOf(r.kind);
              return (
                <li key={r.key} className={r.kind === "note" ? "rounded-lg border border-dashed border-border bg-muted/40 px-3 py-2" : "rounded-lg border border-border px-3 py-2"}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex min-w-0 flex-wrap items-center gap-2">
                      <Badge variant={kind.badge}>{kind.label}</Badge>
                      <span className="text-xs text-muted-foreground">
                        {r.kind === "customer" ? ["added by", r.author || "a member"].join(" ") : r.author || "A member"}
                      </span>
                    </span>
                    <span className="text-xs text-muted-foreground">{whenText(r.writtenAt)}</span>
                  </div>
                  <p className="mt-1 whitespace-pre-line break-words text-sm text-foreground">{r.body}</p>
                </li>
              );
            })}
          </ol>
        </CardContent>
      ) : null}
      <Separator />
      <Composer key={String(props.version)} {...props} />
    </Card>
  );
}

/** The box of one new entry. It starts empty after each write and each fresh read of the ticket. */
function Composer(props: ViewProps) {
  const { form, door, busy, canWrite, block, sample } = props;
  const [kind, setKind] = useState<ReplyKind>("reply");
  const [body, setBody] = useState("");
  const [tried, setTried] = useState(false);
  const [added, setAdded] = useState<FileItem[]>([]);
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // The number of the last pick. A pick that the member skipped has an older number, and its file is dropped.
  const pickRun = useRef(0);
  const problem = tried ? replyProblem(body) : null;
  const full = filesValue(form.files).length + added.length >= MAX_FILES;
  const canPick = typeof door.pickFile === "function" && !sample;
  const off = busy || !canWrite || !!block;
  const verb = kindOf(kind).verb;
  // A file that still uploads is part of the draft, so the page asks before it leaves the box.
  const drafting = !!body.trim() || added.length > 0 || picking;
  const { onDraft } = props;
  useEffect(() => {
    onDraft(drafting);
  }, [drafting, onDraft]);
  // A new box (after a write or a fresh read) starts empty, so the old one holds nothing to ask about.
  useEffect(() => () => onDraft(false), [onDraft]);

  const pick = () => {
    if (!door.pickFile || picking || full || off) return;
    pickRun.current += 1;
    const run = pickRun.current;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "ticket", field: "files", accept: FILE_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (run !== pickRun.current) return;
        setPicking(false);
        if (file) setAdded((list) => [...list, { key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size }]);
      },
      (e: unknown) => {
        if (run !== pickRun.current) return;
        setPicking(false);
        setPickError(e instanceof Error && e.message ? e.message : "The file did not upload. Try again.");
      },
    );
  };
  /** Stop the wait for a file. The entry then goes without it, also when the upload ends later. */
  const skipPick = () => {
    pickRun.current += 1;
    setPicking(false);
  };

  // The box is off while a change waits for its card, because the card already holds the values that it writes.
  return (
    <fieldset disabled={busy} className="m-0 min-w-0 border-0 p-0">
      <CardContent className="flex flex-col gap-3 pt-4">
        <Tabs variant="segmented" chrome="inline" dense activeTab={kind} onTabChange={(id) => setKind(id as ReplyKind)}
          tabs={KINDS.map((k) => ({ id: k.id, label: k.short }))} />
        {kind === "reply" ? (
          <Alert icon="MailX">
            <div className="min-w-0">
              <AlertTitle>The app sends nothing</AlertTitle>
              <AlertDescription>{NO_MAIL}</AlertDescription>
            </div>
          </Alert>
        ) : (
          <p className="text-xs text-muted-foreground">
            {kind === "note" ? "A note is for the team. The customer never sees it." : "Copy in a later message of the customer, from the mail or the chat. A message reopens a ticket that waits on the customer or was solved."}
          </p>
        )}
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label htmlFor="reply-body">{kindOf(kind).label}</Label>
          <Textarea id="reply-body" rows={4} value={body} disabled={!!block} onChange={(e) => setBody(e.target.value)}
            placeholder={kind === "reply" ? "The words that you sent to the customer" : kind === "note" ? "What the team should know" : "The words of the customer"}
            {...(problem ? { "aria-invalid": true as const, "aria-describedby": "reply-body-error" } : {})} />
          {problem ? <p id="reply-body-error" className="text-xs text-destructive">{problem}</p> : null}
        </div>
        {added.length ? (
          <ul className="flex flex-col gap-2" aria-label="Files to add">
            {added.map((f) => (
              <li key={f.key} className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
                <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-sm text-foreground">{f.name}</span>
                  <span className="truncate text-xs text-muted-foreground">
                    {f.id ? "Saved with this entry" : "The preview keeps this file on this screen only. It is not saved."}
                  </span>
                </span>
                <Button variant="ghost" size="sm" onClick={() => setAdded((list) => list.filter((x) => x.key !== f.key))}>Remove</Button>
              </li>
            ))}
          </ul>
        ) : null}
        {pickError ? <p role="alert" className="text-xs text-destructive">{pickError}</p> : null}
      </CardContent>
      <CardFooter className="flex flex-wrap items-center justify-between gap-2">
        {canPick ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" icon="Paperclip" loading={picking} disabled={picking || full || off} onClick={pick}>Attach a file</Button>
            {picking ? <Button variant="ghost" size="sm" onClick={skipPick}>Skip this file</Button> : null}
          </div>
        ) : (
          <span className="text-xs text-muted-foreground">{sample ? "A sample takes no file." : NO_FILES_HERE}</span>
        )}
        <Button variant="primary" size="sm" icon="Plus" loading={busy} disabled={off || picking}
          onClick={() => { setTried(true); if (!replyProblem(body)) props.onReply(kind, body, added); }}>
          {verb}
        </Button>
      </CardFooter>
    </fieldset>
  );
}

/** The files of a saved ticket. Each one opens on a click, because each open reads the whole file. */
function FilesCard({ form, door, sample }: ViewProps) {
  const [shown, setShown] = useState<string | null>(null);
  if (sample) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Files</CardTitle>
        <CardDescription>Screenshots and documents of the ticket, up to {MAX_FILES}. Attach one with a reply or a note.</CardDescription>
      </CardHeader>
      <CardContent>
        {form.files.length === 0 ? (
          <p className="text-sm text-muted-foreground">No file is attached to this ticket.</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label="Files of the ticket">
            {form.files.map((f, i) => (
              <li key={f.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
                <div className="flex min-w-0 items-center gap-3">
                  <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate text-sm text-foreground">{f.name || ["File", i + 1].join(" ")}</span>
                  {f.id && form.id ? (
                    <Button variant="ghost" size="sm" aria-expanded={shown === f.key} onClick={() => setShown(shown === f.key ? null : f.key)}>
                      {shown === f.key ? "Hide" : "Open"}
                    </Button>
                  ) : null}
                </div>
                {shown === f.key && f.id && form.id ? <FileView door={door} object="ticket" record={form.id} field="files" value={{ id: f.id }} /> : null}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
