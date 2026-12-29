"use client";

// ⌘K or Ctrl K: go to any page or any customer.
//
// 🔴 The pages come from `lib/nav.ts`, so the search can never offer a page
// that the menu dropped. The customers are read ONCE, on the first open, from
// the route of the customer list.

import { useCallback, useEffect, useState } from "react";

import { filterJump, orgItems, pageItems, type JumpItem } from "@/lib/palette";
import { NAV } from "@/lib/nav";
import { Icon } from "./Icon";
import { useModal } from "./modal";
import s from "./ui.module.css";

export default function Find() {
  const [open, setOpen] = useState(false);
  const [orgs, setOrgs] = useState<JumpItem[] | null>(null);

  const show = useCallback(() => {
    setOpen(true);
    if (orgs !== null) return;
    void (async () => {
      try {
        const res = await fetch("/api/operator/orgs");
        if (!res.ok) return;
        const body = (await res.json()) as { organizations?: { name?: unknown; slug?: unknown }[] };
        setOrgs(orgItems(body.organizations ?? []));
      } catch {
        // No list is a state, not an error: the pages still work, and the
        // next open reads again.
      }
    })();
  }, [orgs]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (open) setOpen(false);
        // Over an open dialog the search would drop what the person typed.
        else if (!document.querySelector("dialog[open]")) show();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, show]);

  return (
    <>
      <button type="button" className={s.find} onClick={show} aria-label="Find">
        <Icon name="search" />
        <span>Find</span>
        <kbd>⌘K</kbd>
      </button>
      {open && <Results items={[...pageItems(NAV), ...(orgs ?? [])]} onClose={() => setOpen(false)} />}
    </>
  );
}

function Results({ items, onClose }: { items: JumpItem[]; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const ref = useModal(onClose);
  const shown = filterJump(items, q);

  function go(item: JumpItem | undefined) {
    if (!item) return;
    onClose();
    window.location.assign(item.href);
  }

  return (
    <dialog
      ref={ref}
      className={s.palette}
      aria-label="Find"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div>
        <input
          autoFocus
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setSel(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setSel((n) => Math.max(0, Math.min(n + 1, shown.length - 1)));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setSel((n) => Math.max(n - 1, 0));
            } else if (e.key === "Enter") {
              e.preventDefault();
              go(shown[sel]);
            }
          }}
          placeholder="Page or customer"
          aria-label="Page or customer"
          role="combobox"
          aria-expanded="true"
          aria-controls="find-rows"
          aria-activedescendant={shown[sel] ? `find-${sel}` : undefined}
        />
        <ul role="listbox" id="find-rows" aria-label="Results">
          {shown.length === 0 && <li className={s["text-muted"]}>None</li>}
          {shown.map((item, i) => (
            <li
              key={item.href}
              id={`find-${i}`}
              role="option"
              aria-selected={i === sel}
              onMouseEnter={() => setSel(i)}
              onClick={() => go(item)}
            >
              {item.label}
              <span>{item.hint}</span>
            </li>
          ))}
        </ul>
      </div>
    </dialog>
  );
}
