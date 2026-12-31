"use client";

/**
 * The known computers where no agent can start now (FORGE-READY,
 * `metorite_forge.md` §21.6). Each one shows the sentence and the next step of
 * the server. This file makes no words for a reason.
 *
 * ⚠️ No row here is a button, so nobody can pick one. The one button is the
 * fold.
 */

import { useId, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { type NotReadyPlace, leftText } from "../lib/agentPlaces";

/** The sentences. One archived project gives each computer the same one, so it shows once. */
function Reasons({ id, places }: { id?: string; places: readonly NotReadyPlace[] }) {
  const rows = [...new Map(places.map((p) => [leftText(p), p])).values()];
  return (
    <ul id={id} className="space-y-2 text-xs" data-agent-not-ready="">
      {rows.map((p) => (
        <li key={p.id} data-agent-left={p.code}>
          <p className="break-words text-foreground">{p.text}</p>
          {p.step ? <p className="break-words text-muted-foreground">{p.step}</p> : null}
        </li>
      ))}
    </ul>
  );
}

/** The folded line under the list of places: "2 computers are not ready". */
export function NotReadyFold({ places }: { places: readonly NotReadyPlace[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (places.length === 0) return null;
  return (
    <div className="space-y-1" data-agent-not-ready-fold="">
      <Button
        variant="text"
        size="sm"
        icon={open ? "ChevronDown" : "ChevronRight"}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        className="-ml-1 text-muted-foreground"
        onClick={() => setOpen((v) => !v)}
      >
        {BLOCK_COPY.notReady(places.length)}
      </Button>
      {open ? <Reasons id={id} places={places} /> : null}
    </div>
  );
}

/** No place can take a start: the title and each known computer. The host draws no Start. */
export function NoneReady({ places }: { places: readonly NotReadyPlace[] }) {
  return (
    <div className="space-y-2" role="status" data-agent-none-ready="">
      <p className="flex items-center gap-2 text-sm text-foreground">
        <Icon name="Bot" size={14} className="shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 break-words">{BLOCK_COPY.noneReady}</span>
      </p>
      <Reasons places={places} />
    </div>
  );
}
