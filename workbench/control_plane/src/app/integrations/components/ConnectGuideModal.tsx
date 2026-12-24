"use client";

/**
 * "Connect Tally" and "Connect Business Central (on-premises)" in the Add
 * menu of Connections (LCJ-1, task 5677). No view is added.
 *
 * One dialog for each kind. It shows the steps on the customer's computer,
 * Download (only with `link_download`), "Copy these steps", the code box and
 * a "Having trouble?" list. The code box, the approval and the done step are
 * the ones of LNK-4 (`ConnectorPairModal.tsx`): this file only fills its
 * slots, so the approval screens stay as the owner approved them.
 *
 * The words and the rules are in `lib/connectGuide.ts`.
 */

import { useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import { useToast } from "@/components/ui/Toast";

import {
  PICTURE_ALT,
  PICTURE_SLOTS,
  copyText,
  guideDescription,
  guideSteps,
  guideTitle,
  lineWaits,
  liveLine,
  startLivePoll,
  stepLead,
  troubleItems,
  type GuideKind,
  type GuideStep,
} from "../lib/connectGuide";
import type { Connection } from "../lib/connections";
import { downloadUrl } from "../lib/connectorPairing";
import ConnectorDownloadButton from "./ConnectorDownloadButton";
import ConnectorPairModal from "./ConnectorPairModal";

/** The picture of a step, only when its slot holds a real capture (LCJ-8). */
function StepPicture({ step }: { step: GuideStep }) {
  const src = step.picture ? PICTURE_SLOTS[step.picture] : null;
  if (!step.picture || !src) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- a fixed local capture, no resize
    <img
      src={src}
      alt={PICTURE_ALT[step.picture]}
      data-picture={step.picture}
      className="mt-1.5 aspect-video w-full max-w-full rounded-md border border-border object-contain"
    />
  );
}

/** The steps, Download and "Copy these steps": the part above the code box. */
export function GuideSteps({
  kind,
  downloadHref,
  downloadMacos = false,
  onCopy,
}: {
  kind: GuideKind;
  /** Null draws no Download button: the signal is off, or the brand has no host. */
  downloadHref: string | null;
  /** `LINK_DOWNLOAD_MACOS_ON` is on, as the page read it. */
  downloadMacos?: boolean;
  onCopy: (text: string) => void;
}) {
  const steps = guideSteps(kind);
  return (
    <section aria-label="Steps on the computer" className="flex flex-col gap-3">
      <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm text-foreground">
        {steps.map((step) => (
          <li key={step.name} data-step={step.name}>
            <span className="font-medium">{stepLead(step.name)}</span>{" "}
            <span className="text-muted-foreground">{step.text}</span>
            <StepPicture step={step} />
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <ConnectorDownloadButton href={downloadHref} macos={downloadMacos} />
        <Button type="button" variant="secondary" size="sm" icon="Copy" onClick={() => onCopy(copyText(kind, downloadHref))}>
          Copy these steps
        </Button>
      </div>
    </section>
  );
}

/** "Having trouble?": the part below the code box. Folded at first. */
export function GuideTrouble({ kind }: { kind: GuideKind }) {
  const items = troubleItems(kind);
  return (
    <CollapsibleSection label="Having trouble?" icon="HelpCircle" defaultOpen={false} keepMounted>
      <dl className="flex flex-col gap-2 pt-1">
        {items.map((item) => (
          <div key={item.problem} className="text-xs">
            <dt className="font-medium text-foreground">{item.problem}</dt>
            <dd className="text-muted-foreground">{item.fix}</dd>
          </div>
        ))}
      </dl>
    </CollapsibleSection>
  );
}

/**
 * The line of the done step. While it waits for the first poll, it re-reads the
 * connection list on an interval (task 5868). The dialog draws it only on the
 * done step, so it polls nowhere else. It stops when the line settles, at the
 * deadline and on unmount, which a close of the dialog causes.
 */
function GuideLiveLine({
  kind,
  machine,
  name,
  priorStamp,
  rows,
  onPoll,
}: {
  kind: GuideKind;
  machine: string;
  name: string;
  priorStamp: string | null;
  rows: readonly Connection[] | null;
  onPoll: () => void;
}) {
  // The clock moves with each poll, so the render stays pure.
  const [nowMs, setNowMs] = useState(() => Date.now());
  const line = liveLine(kind, machine, name, rows, nowMs, priorStamp);
  const waits = lineWaits(line, machine);
  const poll = useRef(onPoll);
  useEffect(() => {
    poll.current = onPoll;
  });
  useEffect(() => {
    if (!waits) return;
    return startLivePoll(() => {
      setNowMs(Date.now());
      poll.current();
    });
  }, [waits]);
  return <>{line}</>;
}

export default function ConnectGuideModal({
  kind,
  rows,
  download = false,
  downloadMacos = false,
  codeFocus = false,
  reconnectName = null,
  onClose,
  onPaired,
  onPoll,
}: {
  kind: GuideKind;
  /** LCJ-5: "Connect again" opened the dialog. The code box takes the focus. */
  codeFocus?: boolean;
  /** LCJ-5: the name of the link row that pairs again. The approval keeps it, so no second row. */
  reconnectName?: string | null;
  /** The connection rows. The live line after the approval reads them. Null: the read failed. */
  rows: readonly Connection[] | null;
  /** `LINK_DOWNLOAD_ON` is on, as the page read it (`link_download`). */
  download?: boolean;
  /** `LINK_DOWNLOAD_MACOS_ON` is on too, as the page read it. */
  downloadMacos?: boolean;
  onClose: () => void;
  onPaired: () => void;
  /** Re-read the connection list: the page passes `invalidateConnections`. */
  onPoll: () => void;
}) {
  const toast = useToast();
  const downloadHref = download ? downloadUrl() : null;
  const copy = (text: string) => {
    void navigator.clipboard
      .writeText(text)
      .then(() => toast.show({ key: "connect-guide:copy", variant: "success", title: "Steps copied" }))
      .catch(() =>
        toast.show({ key: "connect-guide:copy", variant: "error", title: "Could not copy", description: text }),
      );
  };
  return (
    <ConnectorPairModal
      rows={rows}
      title={guideTitle(kind)}
      description={guideDescription(kind)}
      size="lg"
      codeFocus={codeFocus}
      reconnectName={reconnectName}
      intro={<GuideSteps kind={kind} downloadHref={downloadHref} downloadMacos={downloadMacos} onCopy={copy} />}
      outro={<GuideTrouble kind={kind} />}
      doneLine={({ machine, name, priorStamp }) => (
        <GuideLiveLine kind={kind} machine={machine} name={name} priorStamp={priorStamp} rows={rows} onPoll={onPoll} />
      )}
      onClose={onClose}
      onPaired={onPaired}
    />
  );
}
