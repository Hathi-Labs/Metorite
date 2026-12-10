"use client";

/**
 * "Is it on my website?" at the top of the Share tab of a live form
 * (CRM-M10-UX-5, task 5015). It waits for the website, then turns green with no
 * reload. The rules and the words are in `lib/forms/embedDiagnose.ts`.
 *
 * A read tells the section which websites it saw, and nothing else. It never
 * touches what the editor edits, so edits that are not saved stay.
 */

import { useEffect, useRef, useState } from "react";

import { StatusChip } from "@/components/StatusChip";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import {
  connectionChip,
  connectionOf,
  connectionWords,
  HELP_QUESTION,
  helpItems,
  pageOf,
  seenAgo,
  watchSeen,
} from "../../lib/forms/embedDiagnose";
import { getFormsApi } from "../../lib/forms/formsApi";
import type { Form, FormEmbed, SeenOn } from "../../lib/forms/types";
import { CodeBox, CopyButton } from "./EmbedTab";

/** The mark, as one drawing of the reads. */
export function ConnectedView({
  seen,
  nowMs,
  watching,
  onCheck,
}: {
  seen: readonly SeenOn[];
  nowMs: number;
  /** The tab still reads by itself. */
  watching: boolean;
  onCheck: () => void;
}) {
  const connection = connectionOf(seen, nowMs);
  const { state } = connection;
  const chip = connectionChip(state);
  const { title, line } = connectionWords(connection, nowMs, watching);
  return (
    <div className="rounded-lg border border-border bg-card/40 p-3" data-forms-connection={state}>
      <div className="space-y-1" role="status">
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <StatusChip accent={chip.accent} label={chip.label} />
          <span className="min-w-0 break-all font-medium text-foreground">{title}</span>
        </p>
        <p className="break-words text-xs text-muted-foreground">{line}</p>
      </div>
      {state !== "connected" && !watching ? (
        <div className="mt-2">
          <Button variant="secondary" size="sm" icon="RefreshCw" onClick={onCheck}>
            Check again
          </Button>
        </div>
      ) : null}
      {seen.length > 1 ? (
        <CollapsibleSection label={`Seen on ${seen.length} pages`} defaultOpen={false} className="mt-1">
          <ul className="space-y-1 text-xs text-muted-foreground">
            {seen.map((s) => (
              <li key={`${s.host} ${s.path}`} className="flex flex-wrap justify-between gap-x-3">
                <span className="min-w-0 break-all text-foreground">{pageOf(s)}</span>
                <span className="shrink-0">{seenAgo(s, nowMs)}</span>
              </li>
            ))}
          </ul>
        </CollapsibleSection>
      ) : null}
    </div>
  );
}

/** Why a form does not show up, behind one line. */
export function EmbedHelp({ embed, allowed, defaultOpen = false }: { embed: FormEmbed; allowed: readonly string[]; defaultOpen?: boolean }) {
  return (
    <CollapsibleSection label={HELP_QUESTION} defaultOpen={defaultOpen}>
      <ul className="space-y-3 text-sm">
        {helpItems(embed, allowed).map((item) => (
          <li key={item.title} className="space-y-1">
            <p className="font-medium text-foreground">{item.title}</p>
            <p className="break-words text-muted-foreground">{item.text}</p>
            {item.copy ? (
              <div className="space-y-2 pt-1">
                <CodeBox text={item.copy} label="Line for your web person" />
                <CopyButton text={item.copy} label="the line for your web person" caption="Copy this line" />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </CollapsibleSection>
  );
}

export default function ConnectedMark({
  form,
  embed,
  onSeen,
}: {
  form: Form;
  embed: FormEmbed;
  /** A read found these pages. */
  onSeen?: (seen: SeenOn[]) => void;
}) {
  // What the last read of this tab said, and when. Null before the first one.
  const [read, setRead] = useState<{ seen: SeenOn[]; at: number } | null>(null);
  const [openedAt] = useState(() => Date.now());
  const [round, setRound] = useState(0);
  const [endedRound, setEndedRound] = useState(-1);
  const tell = useRef(onSeen);
  useEffect(() => {
    tell.current = onSeen;
  });
  useEffect(() => {
    let live = true;
    const stop = watchSeen(
      async () => {
        const seen = (await getFormsApi().get(form.id)).seen_on ?? [];
        const at = Date.now();
        if (live) {
          setRead({ seen, at });
          if (seen.length > 0) tell.current?.(seen);
        }
        return connectionOf(seen, at).state === "connected";
      },
      () => setEndedRound(round),
    );
    return () => {
      live = false;
      stop();
    };
  }, [form.id, round]);

  return (
    <div className="space-y-2">
      <ConnectedView
        seen={read?.seen ?? form.seen_on ?? []}
        nowMs={read?.at ?? openedAt}
        watching={endedRound !== round}
        onCheck={() => setRound((n) => n + 1)}
      />
      <EmbedHelp embed={embed} allowed={form.allowed_origins ?? []} />
    </div>
  );
}
