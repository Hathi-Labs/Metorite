"use client";

import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import { fixSignatureImages, getSignatureSettings } from "../lib/api";
import { fixError } from "../lib/signatureForm";
import { embeddedImages, embeddedWords } from "../lib/signatureImages";
import { UPLOAD_OFF, removedLine, runSave } from "../lib/signatureSave";
import type { AssistantSettings } from "../lib/types";

/**
 * "One image in your signature may not show in Gmail", with "Fix it" (WS-17
 * SG-3c, `email_app_master_plan.md` §23.3.9). It draws nothing for a signature
 * with no picture inside its text, for a mailbox that uses a layout, and for a
 * company with the form off. The settings do not say the last two, so a
 * signature with such a picture asks for its row once.
 */
export function SignatureImageFix({ settings, onFixed }: {
  settings: AssistantSettings;
  /** The stored signature changed, so the card and the composers read again. */
  onFixed: () => void;
}) {
  const accountId = settings.account_id;
  const count = embeddedImages(settings.signature);
  const [own, setOwn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  // A change of the layout changes `signature_text`, so the row is read again.
  useEffect(() => {
    if (!count) return;
    let live = true;
    getSignatureSettings(accountId).then(
      (row) => { if (live) setOwn(row.mode === "custom"); },
      () => { if (live) setOwn(false); },
    );
    return () => { live = false; };
  }, [accountId, count, settings.signature_text]);

  const fix = async () => {
    setBusy(true);
    setError(null);
    try {
      const { signature_removed } = await runSave(accountId, fixSignatureImages(accountId));
      setDone(["Your signature is repaired. Each picture has its own web address now.",
        removedLine(signature_removed)].filter(Boolean).join(" "));
      onFixed();
    } catch (e) {
      setError(fixError(e));
    }
    setBusy(false);
  };

  if (done) {
    return <p role="status" data-signature-fixed className="text-xs text-muted-foreground">{done}</p>;
  }
  if (!count || !own) return null;
  const off = settings.signature_image_upload === false;
  return (
    <div data-signature-embedded={count}
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-secondary/40 px-3 py-2">
      <p className="flex min-w-0 flex-1 basis-56 items-start gap-2 text-xs text-foreground">
        <Icon name="AlertTriangle" size={14} className="mt-0.5 shrink-0 text-warning" />
        <span>{embeddedWords(count)}</span>
      </p>
      <Button variant="secondary" size="sm" icon="Wrench" loading={busy} disabled={off}
        onClick={() => void fix()}>
        {busy ? "Fixing…" : "Fix it"}
      </Button>
      {(error || off) && (
        <p role={error ? "alert" : undefined}
          className={`basis-full text-xs ${error ? "text-destructive" : "text-muted-foreground"}`}>
          {error ?? UPLOAD_OFF}
        </p>
      )}
    </div>
  );
}
