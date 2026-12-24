"use client";

/**
 * The logo of the app in the bar of the Studio IDE (STU-LOGO, task 5588).
 *
 * Interaction: the owner clicks the logo in the bar. A menu opens with Generate
 * logo (Regenerate when the app has one) and Upload image. Generate asks the
 * picture service for one logo, which is charged. Upload opens the file picker.
 * While the write runs the logo dims, the menu is off, and a spinner with the
 * verb shows beside the logo (DESIGN_SYSTEM.md §12 beat 2): a picture takes 10
 * to 60 s. Then the new logo shows and the draft is read again, because the
 * logo key moves the hash of the draft. A refusal shows as one line beside the
 * logo.
 *
 * **A logo that is still on its way** (PR 4187 re-review). When the BFF stops waiting at 300 s,
 * the gateway still makes the logo. The answer `logo_pending` shows `LOGO_PENDING` with a spinner,
 * not a failure, and the menu stays off. The draft poll of the page (`draftWatch`, each 5 s) reads
 * the new stamp, and the line goes. After `LOGO_PENDING_LIMIT_MS`, longer than each bound of the
 * gateway, a logo that never came shows `LOGO_FAILED`.
 *
 * **A replace asks first** (§12 beat 4, PR 4187 review P1-2). The store keeps
 * one logo, and no revision keeps an old one, so Regenerate and an upload over
 * a logo cannot be undone. Each one opens the one `ConfirmDialog` with the words
 * of `logoAsk`. A first logo replaces nothing, so it asks nothing.
 *
 * The menu is the shared `ContextMenu`, portalled to `<body>` as `CardMenu`
 * does. The file input is hidden behind a menu item (AGENTS rule 3).
 * Fence: `LogoMenu.test.tsx`.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { ContextMenu } from "@/components/ContextMenu";
import Icon, { themedIcon } from "@/components/Icon";
import { PackageLogo } from "@/components/studio/PackageLogo";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { LOGO_FAILED, LOGO_PENDING, makeLogo, uploadLogo, type LogoResult } from "@/lib/studio/logoApi";

export interface LogoMenuProps {
  pkg: string;
  name: string;
  /** The stamp of the logo in the draft manifest, or none. */
  stamp: string | null;
  /** Called after a logo is kept, so the page reads the draft again. */
  onChanged: () => void;
}

/** The names of the menu items. The first changes with the state of the app. */
export const LOGO_MENU = { make: "Generate logo", again: "Regenerate", upload: "Upload image" } as const;

/** How long the menu waits for a logo that is still on its way: longer than the gateway (750 s). */
export const LOGO_PENDING_LIMIT_MS = 15 * 60_000;

/** The two acts of the menu. */
export type LogoAct = "make" | "upload";

/** The words of the spinner while an act runs (§12 beat 2). */
export const LOGO_BUSY: Record<LogoAct, string> = { make: "Making the logo…", upload: "Uploading the logo…" };

export interface LogoAsk {
  title: string;
  body: string;
  confirmLabel: string;
  icon: string;
}

/**
 * The question before an act, or null when the act replaces no logo. A
 * Regenerate also names its cost: one picture from the AI credits of the org.
 */
export function logoAsk(act: LogoAct, stamp: string | null): LogoAsk | null {
  if (!stamp) return null;
  if (act === "make") {
    return {
      title: "Make a new logo?",
      body: "This uses one picture from your organization's AI credits. The new logo replaces the current one. This cannot be undone.",
      confirmLabel: "Make a new logo",
      icon: "Sparkles",
    };
  }
  return {
    title: "Replace the logo?",
    body: "The image replaces the current logo. This cannot be undone.",
    confirmLabel: "Replace the logo",
    icon: "Upload",
  };
}

const MENU_WIDTH = 184;

export default function LogoMenu({ pkg, name, stamp, onChanged }: LogoMenuProps) {
  const trigger = useRef<HTMLSpanElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const [busy, setBusy] = useState<LogoAct | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // The act that waits for the answer of the dialog, with the file of an upload.
  const [asking, setAsking] = useState<{ act: LogoAct; file: Blob | null } | null>(null);
  // A generate that the BFF stopped waiting for: the stamp of before. A new stamp ends the wait.
  const [waiting, setWaiting] = useState<{ from: string | null } | null>(null);
  const pending = waiting !== null && waiting.from === stamp;
  // The page keeps one IDE across apps, and the caller keys this menu by the app (task 6691). A write that ends
  // after the member left the app must not touch the page, because `onChanged` reads the draft of the app of the write.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  useEffect(() => {
    if (!pending) return undefined;
    const timer = window.setTimeout(() => { setWaiting(null); setProblem(LOGO_FAILED); }, LOGO_PENDING_LIMIT_MS);
    return () => window.clearTimeout(timer);
  }, [pending]);

  const close = () => {
    setAt(null);
    trigger.current?.querySelector("button")?.focus();
  };
  const toggle = () => {
    const rect = trigger.current?.getBoundingClientRect();
    if (busy || pending || at || !rect) { setAt(null); return; }
    setAt({ x: Math.max(4, Math.min(rect.left, window.innerWidth - MENU_WIDTH - 4)), y: rect.bottom + 4 });
  };
  const run = async (act: LogoAct, job: () => Promise<LogoResult>) => {
    const before = stamp;
    setBusy(act);
    setProblem(null);
    setWaiting(null);
    const result = await job();
    if (!alive.current) return;
    setBusy(null);
    if (result.ok) onChanged();
    else if (result.pending) setWaiting({ from: before });
    else setProblem(result.message);
  };
  const go = (act: LogoAct, file: Blob | null) => {
    if (act === "make") void run("make", () => makeLogo(pkg));
    else if (file) void run("upload", () => uploadLogo(pkg, file));
  };
  // A replace asks first. A first logo runs at once.
  const start = (act: LogoAct, file: Blob | null) => {
    if (logoAsk(act, stamp)) setAsking({ act, file });
    else go(act, file);
  };
  const ask = asking ? logoAsk(asking.act, stamp) : null;

  return (
    <span ref={trigger} className="mr-2 inline-flex items-center gap-2 align-text-bottom">
      <button
        type="button" data-logo-menu aria-label={`Logo of ${name}`} aria-haspopup="menu" aria-expanded={at !== null}
        aria-busy={busy !== null || pending} disabled={busy !== null || pending} onClick={toggle}
        className={`inline-flex rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${busy || pending ? "opacity-50" : ""}`}
      >
        <PackageLogo pkg={pkg} stamp={stamp} name={name} size="sm" />
      </button>
      <input
        ref={picker} type="file" className="hidden" accept="image/png,image/jpeg,image/webp" tabIndex={-1}
        aria-label="Upload an image as the app logo"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) start("upload", file);
        }}
      />
      {busy ? (
        <span role="status" data-logo-busy className="inline-flex items-center gap-1 text-[11px] font-normal text-muted-foreground">
          <Icon name="Loader2" size={12} className="animate-spin" />
          {LOGO_BUSY[busy]}
        </span>
      ) : null}
      {pending ? (
        <span role="status" data-logo-pending title={LOGO_PENDING}
          className="inline-flex items-center gap-1 text-[11px] font-normal text-muted-foreground">
          <Icon name="Loader2" size={12} className="animate-spin" />
          <span className="max-w-[22ch] truncate">{LOGO_PENDING}</span>
        </span>
      ) : null}
      {problem ? <span role="alert" title={problem} className="max-w-[20ch] truncate text-[11px] font-normal text-destructive">{problem}</span> : null}
      {at
        ? createPortal(
          <div onKeyDown={(e) => { if (e.key === "Tab") { e.preventDefault(); close(); } }}>
            <ContextMenu x={at.x} y={at.y} autoFocus onClose={close}
              items={[
                { kind: "item", label: stamp ? LOGO_MENU.again : LOGO_MENU.make, icon: themedIcon("Sparkles"),
                  onSelect: () => start("make", null) },
                { kind: "item", label: LOGO_MENU.upload, icon: themedIcon("Upload"), onSelect: () => picker.current?.click() },
              ]} />
          </div>,
          document.body,
        )
        : null}
      {asking && ask ? (
        <ConfirmDialog
          open
          title={ask.title}
          body={ask.body}
          confirmLabel={ask.confirmLabel}
          icon={ask.icon}
          onConfirm={() => {
            const { act, file } = asking;
            setAsking(null);
            go(act, file);
          }}
          onCancel={() => setAsking(null)}
        />
      ) : null}
    </span>
  );
}
