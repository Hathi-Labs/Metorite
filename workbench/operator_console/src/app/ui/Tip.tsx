"use client";

// The one tooltip. Any element with `data-tip` gets it, on hover and on
// keyboard focus.
//
// It is a manual popover, so it draws in the top layer: a table that scrolls
// cannot cut it, and it shows over an open dialog.

import { useEffect, useRef } from "react";

import s from "./ui.module.css";

export default function Tip() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const tip = ref.current;
    if (!tip || typeof tip.showPopover !== "function") return;
    let on: Element | null = null;
    const hide = () => {
      on = null;
      if (tip.matches(":popover-open")) tip.hidePopover();
    };
    const show = (e: Event) => {
      const at = e.target instanceof Element ? e.target.closest("[data-tip]") : null;
      const words = at?.getAttribute("data-tip");
      if (!at || !words) return hide();
      if (at === on) return;
      // A mouse click also focuses. Only a keyboard focus asks for the words.
      if (e.type === "focusin" && !at.matches(":focus-visible")) return;
      hide();
      on = at;
      // A bar of a chart: "28 Dec: 10 people" draws the value, then its day.
      const of = at.getAttribute("data-tip-of");
      if (of && words.startsWith(`${of}: `)) {
        const value = document.createElement("b");
        value.textContent = words.slice(of.length + 2);
        tip.replaceChildren(value, of);
      } else {
        tip.textContent = words;
      }
      tip.showPopover();
      const r = at.getBoundingClientRect();
      const left = r.left + r.width / 2 - tip.offsetWidth / 2;
      tip.style.left = `${Math.max(4, Math.min(window.innerWidth - tip.offsetWidth - 4, left))}px`;
      const above = r.top - tip.offsetHeight - 6;
      tip.style.top = `${above < 4 ? r.bottom + 6 : above}px`;
    };
    // A tap points and clicks at once. On a chart it must show the words.
    let touch = false;
    const point = (e: PointerEvent) => {
      touch = e.pointerType === "touch";
    };
    const click = () => {
      if (!(touch && on?.hasAttribute("data-tip-of"))) hide();
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && hide();
    document.addEventListener("mouseover", show);
    document.addEventListener("focusin", show);
    document.addEventListener("focusout", hide);
    document.addEventListener("pointerdown", point, true);
    document.addEventListener("click", click);
    // On the way down: an open dialog keeps its Escape to itself.
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", hide, true);
    return () => {
      document.removeEventListener("mouseover", show);
      document.removeEventListener("focusin", show);
      document.removeEventListener("focusout", hide);
      document.removeEventListener("pointerdown", point, true);
      document.removeEventListener("click", click);
      document.removeEventListener("keydown", key, true);
      window.removeEventListener("scroll", hide, true);
    };
  }, []);
  // Each control already has the words as its accessible name.
  return <div ref={ref} className={s.tip} popover="manual" aria-hidden="true" />;
}
