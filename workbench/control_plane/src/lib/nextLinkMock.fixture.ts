/**
 * A stand-in for `next/link` in a node test (task 4883).
 *
 * vitest here is node-env with no DOM, so a click cannot be dispatched. The
 * stub draws a plain `<a>` with the props of the link, and it keeps each
 * `onClick` it was handed. `click()` then plays one click.
 *
 * It follows the order of the real link (`next/dist/client/app-dir/link.js`):
 * the caller's `onClick` runs first. Then a click that nothing prevented, with
 * the primary button and no modifier key, navigates in this tab. A modified
 * click stays with the browser, which opens a tab. So a pill that calls
 * `preventDefault` by itself fails these tests.
 */
import { createElement, type ReactNode } from "react";

import type { ClickModifiers } from "@/lib/controlLink";

type ClickEvent = ClickModifiers & { preventDefault: () => void; stopPropagation: () => void };

export interface RenderedLink {
  href: string;
  prefetch: unknown;
  onClick: (event: ClickEvent) => void;
}

export interface ClickOutcome {
  /** The link stopped the click, so a row around it does not act. */
  stopped: boolean;
  /** The browser still owns the click: a modified click opens a tab. */
  leftToBrowser: boolean;
}

/** The module for `vi.mock("next/link", …)`. Each link with an `onClick` goes into `links`. */
export function nextLinkModule(links: RenderedLink[]) {
  return {
    default: ({
      href,
      prefetch,
      onClick,
      children,
      ...rest
    }: { href: string; prefetch?: unknown; onClick?: RenderedLink["onClick"]; children?: ReactNode } & Record<
      string,
      unknown
    >) => {
      if (onClick) links.push({ href, prefetch, onClick });
      return createElement("a", { href, ...rest }, children);
    },
  };
}

/** Play one click on a link. `navigate` is the push of the app router. */
export function click(link: RenderedLink, navigate: (href: string) => void, modifiers: ClickModifiers = {}): ClickOutcome {
  let prevented = false;
  let stopped = false;
  const event: ClickEvent = {
    button: 0,
    metaKey: false,
    ctrlKey: false,
    shiftKey: false,
    altKey: false,
    ...modifiers,
    get defaultPrevented() {
      return prevented;
    },
    preventDefault: () => {
      prevented = true;
    },
    stopPropagation: () => {
      stopped = true;
    },
  };
  link.onClick(event);
  const modified = event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
  const leftToBrowser = !prevented && Boolean(modified);
  if (!prevented && !modified) {
    prevented = true;
    navigate(link.href);
  }
  return { stopped, leftToBrowser };
}
