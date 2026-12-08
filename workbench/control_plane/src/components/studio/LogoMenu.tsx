"use client";

/**
 * The logo of the app in the bar of the Studio IDE (STU-LOGO, task 5588).
 *
 * Interaction: the owner clicks the logo in the bar. A menu opens with Generate
 * logo (Regenerate when the app has one) and Upload image. Generate asks the
 * picture service for one logo, which is charged. Upload opens the file picker.
 * While the write runs the logo dims and the menu is off. Then the new logo
 * shows and the draft is read again, because the logo key moves the hash of the
 * draft. A refusal shows as one line beside the logo.
 *
 * The menu is the shared `ContextMenu`, portalled to `<body>` as `CardMenu`
 * does. The file input is hidden behind a menu item (AGENTS rule 3).
 * Fence: `LogoMenu.test.tsx`.
 */
import { useRef, useState } from "react";
import { createPortal } from "react-dom";

import { ContextMenu } from "@/components/ContextMenu";
import { themedIcon } from "@/components/Icon";
import { PackageLogo } from "@/components/studio/PackageLogo";
import { makeLogo, uploadLogo, type LogoResult } from "@/lib/studio/logoApi";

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

const MENU_WIDTH = 184;

export default function LogoMenu({ pkg, name, stamp, onChanged }: LogoMenuProps) {
  const trigger = useRef<HTMLSpanElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const close = () => {
    setAt(null);
    trigger.current?.querySelector("button")?.focus();
  };
  const toggle = () => {
    const rect = trigger.current?.getBoundingClientRect();
    if (busy || at || !rect) { setAt(null); return; }
    setAt({ x: Math.max(4, Math.min(rect.left, window.innerWidth - MENU_WIDTH - 4)), y: rect.bottom + 4 });
  };
  const run = async (job: () => Promise<LogoResult>) => {
    setBusy(true);
    setProblem(null);
    const result = await job();
    setBusy(false);
    if (result.ok) onChanged();
    else setProblem(result.message);
  };

  return (
    <span ref={trigger} className="mr-2 inline-flex items-center gap-2 align-text-bottom">
      <button
        type="button" data-logo-menu aria-label={`Logo of ${name}`} aria-haspopup="menu" aria-expanded={at !== null}
        aria-busy={busy} disabled={busy} onClick={toggle}
        className={`inline-flex rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${busy ? "opacity-50" : ""}`}
      >
        <PackageLogo pkg={pkg} stamp={stamp} name={name} size="sm" />
      </button>
      <input
        ref={picker} type="file" className="hidden" accept="image/png,image/jpeg,image/webp" tabIndex={-1}
        aria-label="Upload an image as the app logo"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) void run(() => uploadLogo(pkg, file));
        }}
      />
      {busy ? <span role="status" className="sr-only">Making the app logo</span> : null}
      {problem ? <span role="alert" title={problem} className="max-w-[28ch] truncate text-[11px] font-normal text-destructive">{problem}</span> : null}
      {at
        ? createPortal(
          <div onKeyDown={(e) => { if (e.key === "Tab") { e.preventDefault(); close(); } }}>
            <ContextMenu x={at.x} y={at.y} autoFocus onClose={close}
              items={[
                { kind: "item", label: stamp ? LOGO_MENU.again : LOGO_MENU.make, icon: themedIcon("Sparkles"),
                  onSelect: () => void run(() => makeLogo(pkg)) },
                { kind: "item", label: LOGO_MENU.upload, icon: themedIcon("Upload"), onSelect: () => picker.current?.click() },
              ]} />
          </div>,
          document.body,
        )
        : null}
    </span>
  );
}
