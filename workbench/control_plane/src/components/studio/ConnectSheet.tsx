"use client";

/**
 * Connect in place (WS-STU I8a, `ai_studio.md` §8.1 and §14 I8a): the lines of the connections of a
 * draft, and the Connect sheet that one of them opens.
 *
 * Interaction: the owner of an app sees one line for each connection that the draft names. A met one
 * reads "<provider> is connected." An unmet one has Connect. Connect opens a sheet over Studio that
 * says where Metorite goes, and its button opens the connect page of the owning app with the way
 * back to this app. A member who may not connect sees one sentence and no button. A name that the
 * gateway cannot check (a mailbox, a WhatsApp number, a key of the console) blocks the app: its line says
 * so and names the next step, with no button. A read that failed shows one line with Retry, so it never
 * looks like a draft with no connection. Retry shows its busy state while the next read runs.
 *
 * Ask an admin (WS-STU I8b-2, `ai_studio.md` §8.2): the line of a member who may not connect has Ask an
 * admin. One press sends the ask, and the line then reads "You asked an admin to connect X" with
 * Withdraw. Withdraw puts the line back. The gateway decides if the member may ask, and a refusal
 * shows its words under the line. The line says that admins see the name of the member and of the app.
 *
 * The sheet is the AF-6 pattern (`StudioFormDialog.tsx`): the shared `Modal`, a sheet on a phone. The
 * button is a link to the server's `setup_href` (`lib/studio/connect.ts`), so the leave guard of the
 * IDE asks before an unsaved draft goes. Studio copies no connect flow and no link of its own.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import { useBelowSm } from "@/components/studio/StudioFormDialog";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { invalidate } from "@/lib/dataCache";
import {
  ASK_PRIVACY, askAdmin, askedText, connectionsKey, sheetCopy, subject, withdrawAsk, type ConnectLine,
  type ConnectionRow,
} from "@/lib/studio/connect";
import { productName } from "@/lib/brand";

const LINE_ICON: Record<ConnectLine["kind"], { name: string; className: string }> = {
  met: { name: "CircleCheck", className: "text-success" },
  connect: { name: "Plug", className: "text-warning" },
  ask: { name: "Lock", className: "text-muted-foreground" },
  blocked: { name: "Ban", className: "text-warning" },
};

export interface ConnectSheetProps {
  /** The line whose sheet is open, or null when it is closed. */
  line: Extract<ConnectLine, { kind: "connect" }> | null;
  onClose: () => void;
}

/** The sheet over Studio. Its one action is a link to the connect page of the owning app. */
export default function ConnectSheet({ line, onClose }: ConnectSheetProps) {
  const phone = useBelowSm();
  const copy = line ? sheetCopy(line.row) : null;
  return (
    <Modal open={line !== null} onClose={onClose} title={copy?.title} icon="Plug"
      placement={phone ? "sheet" : "center"} size="md">
      {line && copy ? (
        <div className="flex flex-col gap-4 p-4">
          <p className="text-sm text-foreground">{copy.body}</p>
          {line.href === null ? (
            <p role="alert" className="text-xs text-destructive">
              {productName()} has no connect page for {line.row.label}. Ask an admin to connect it in Integrations.
            </p>
          ) : null}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" icon="ArrowRight" href={line.href ?? undefined}
              disabled={line.href === null}>
              {copy.action}
            </Button>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}

export interface ConnectLinesProps {
  lines: readonly ConnectLine[];
  /** The words of a read that failed (`CONNECTIONS_READ_FAILED`), or null. */
  failure?: string | null;
  /** Read the connections again. */
  onRetry?: () => void;
  /** A read runs now: Retry shows its busy state, so a second failure is visible. */
  retrying?: boolean;
}

/**
 * The word of the button of a Connect line. A row whose own connection stopped working (`broken`, WS-STU
 * I10a-3) reads "Reconnect". Every other row reads "Connect".
 */
export function connectVerb(row: Pick<ConnectionRow, "reason">): "Connect" | "Reconnect" {
  return row.reason === "broken" ? "Reconnect" : "Connect";
}

/** The lines of the connections, with the one sheet that a Connect opens. */
export function ConnectLines({ lines, failure = null, onRetry, retrying = false }: ConnectLinesProps) {
  const [open, setOpen] = useState<Extract<ConnectLine, { kind: "connect" }> | null>(null);
  // The state of an ask that this page changed. It wins over the last read, which the next read replaces.
  const [asked, setAsked] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<Record<string, string>>({});
  const send = async (line: Extract<ConnectLine, { kind: "ask" }>, ask: boolean) => {
    const name = line.row.name;
    setBusy(name);
    setRefusal((r) => Object.fromEntries(Object.entries(r).filter(([k]) => k !== name)));
    const result = await (ask ? askAdmin(line.pkg, name) : withdrawAsk(line.pkg, name));
    setBusy(null);
    if (result.ok) {
      setAsked((a) => ({ ...a, [name]: ask }));
      invalidate(connectionsKey(line.pkg));
    } else {
      setRefusal((r) => ({ ...r, [name]: result.message }));
    }
  };
  if (lines.length === 0 && failure === null) return null;
  return (
    <>
      <ul aria-label="Connections" className="mb-2 space-y-1">
        {failure !== null ? (
          <li className="flex min-h-7 items-center gap-2 text-xs">
            <Icon name="CircleAlert" size={14} className="shrink-0 text-warning" />
            {/* Retry sits beside the words: the shell's outage notice can cover the far right during a restart. */}
            <span className="min-w-0 break-words text-foreground">{failure}</span>
            {onRetry ? (
              <Button variant="secondary" size="sm" icon="RefreshCw" onClick={onRetry} loading={retrying}
                aria-label="Retry the check of the connections">
                Retry
              </Button>
            ) : null}
          </li>
        ) : null}
        {lines.map((line) => {
          const icon = LINE_ICON[line.kind];
          const isAsked = line.kind === "ask" ? asked[line.row.name] ?? line.asked : false;
          const text = line.kind === "ask" && isAsked ? askedText(line.row) : line.text;
          const note = line.kind === "ask" ? refusal[line.row.name] : undefined;
          return (
            <li key={line.row.name} className="flex min-h-7 flex-wrap items-center gap-x-2 text-xs">
              <Icon name={line.kind === "ask" && isAsked ? "Send" : icon.name} size={14}
                className={`shrink-0 ${icon.className}`} />
              <span className="min-w-0 flex-1 break-words text-foreground">{text}</span>
              {line.kind === "ask" ? (
                isAsked ? (
                  <Button variant="ghost" size="sm" icon="Undo2" onClick={() => void send(line, false)}
                    loading={busy === line.row.name} aria-label={`Withdraw the ask to connect ${subject(line.row)}`}>
                    Withdraw
                  </Button>
                ) : (
                  <Button variant="secondary" size="sm" icon="Send" onClick={() => void send(line, true)}
                    loading={busy === line.row.name} aria-label={`Ask an admin to connect ${subject(line.row)}`}>
                    Ask an admin
                  </Button>
                )
              ) : null}
              {line.kind === "connect" ? (
                <Button variant="secondary" size="sm" icon="Plug" onClick={() => setOpen(line)}
                  aria-label={`${connectVerb(line.row)} ${subject(line.row)}`}>
                  {connectVerb(line.row)}
                </Button>
              ) : null}
              {line.kind === "ask" && !isAsked ? (
                <span className="basis-full pl-6 text-muted-foreground">{ASK_PRIVACY}</span>
              ) : null}
              {note ? <span role="alert" className="basis-full pl-6 text-destructive">{note}</span> : null}
            </li>
          );
        })}
      </ul>
      <ConnectSheet line={open} onClose={() => setOpen(null)} />
    </>
  );
}
