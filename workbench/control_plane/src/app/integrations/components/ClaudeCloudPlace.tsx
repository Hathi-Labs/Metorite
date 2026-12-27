"use client";

/**
 * The "Claude cloud" block of the AI agents view (CLD-3b, `metorite_forge.md`
 * §19.3): the member adds or removes their Claude cloud place.
 *
 * Who does what, and what they see next: a member connects claude.ai with the
 * steps, presses "Add Claude cloud", and the block says that the place is a
 * choice when they start an agent. Remove brings the steps back, so it is its
 * own undo and asks nothing.
 *
 * The view draws it only while the server sends the `cloud_places` key
 * (`FORGE_PLACES_ORGS`).
 */

import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { invalidate } from "@/lib/dataCache";

import {
  AGENTS_KEY_PREFIX,
  CLAUDE_CLOUD,
  CLOUD_PLACE_ANCHOR,
  CLOUD_PLACE_COPY as COPY,
  MCP_URL,
  addCloudPlace,
  agentClients,
  removeCloudPlace,
  type CloudPlaceRow,
} from "../lib/agents";

/** The steps of the claude.ai client, from the one table of the clients. */
const STEPS = agentClients().find((client) => client.id === "claude-ai")?.steps ?? [];

export default function ClaudeCloudPlace({
  places,
  onCopy,
}: {
  places: readonly CloudPlaceRow[];
  onCopy: (text: string, what: string) => void;
}) {
  const place = places.find((row) => row.kind === CLAUDE_CLOUD) ?? null;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const section = useRef<HTMLElement | null>(null);

  // "Add a place" of the picker links here. The block draws after a read, so the
  // browser has already looked for the hash and found nothing.
  useEffect(() => {
    if (window.location.hash === `#${CLOUD_PLACE_ANCHOR}`) section.current?.scrollIntoView({ block: "center" });
  }, []);

  async function change(act: () => Promise<void>, failed: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await act();
      invalidate(AGENTS_KEY_PREFIX);
    } catch {
      setError(failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      ref={section}
      id={CLOUD_PLACE_ANCHOR}
      aria-labelledby="agents-cloud-title"
      data-testid="agents-cloud-place"
      data-added={place ? "" : undefined}
      className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start gap-3">
        <Icon name="Cloud" size={16} className="mt-0.5 shrink-0 text-muted-foreground" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 id="agents-cloud-title" className="text-sm font-semibold text-foreground">
            {COPY.title}
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">{COPY.body}</p>
        </div>
        {place ? (
          <Button
            variant="secondary"
            size="sm"
            loading={busy}
            aria-label={`${COPY.remove} ${COPY.title}`}
            onClick={() => void change(() => removeCloudPlace(place.cloud_place_id), COPY.removeFailed)}
          >
            {COPY.remove}
          </Button>
        ) : null}
      </div>

      {place ? (
        <p role="status" className="flex items-start gap-2 text-xs text-foreground">
          <Icon name="Check" size={14} className="mt-px shrink-0 text-success" aria-hidden />
          <span>{COPY.added}</span>
        </p>
      ) : (
        <>
          <p className="text-xs text-foreground">{COPY.setup}</p>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs text-foreground">
              {MCP_URL}
            </code>
            <Button
              variant="ghost"
              size="icon-sm"
              icon="Copy"
              onClick={() => onCopy(MCP_URL, "Address")}
              aria-label="Copy the address for claude.ai"
            />
          </div>
          <ol className="flex list-decimal flex-col gap-1 pl-5 text-xs text-muted-foreground">
            {STEPS.map((step) => (
              <li key={step.text}>{step.text}</li>
            ))}
          </ol>
          <div>
            <Button
              size="sm"
              variant="secondary"
              icon="Plus"
              loading={busy}
              onClick={() => void change(addCloudPlace, COPY.addFailed)}
            >
              {COPY.add}
            </Button>
          </div>
        </>
      )}

      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </section>
  );
}
