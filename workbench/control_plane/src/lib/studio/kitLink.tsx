/**
 * `next/link` in the frame build of the kit (L4 pin 4, task 4784).
 *
 * The code frame of a custom screen has no Next router. So the frame build
 * (`frameRuntime.ts`) resolves `next/link` to this file, and a link of a kit block
 * draws as a plain `<a>` with the same classes. The app never imports this file.
 *
 * A click never moves the frame (L1a D5, task 4785). In a srcdoc frame a relative
 * href resolves against the URL of the parent, so a plain click would send the
 * frame away. The screen SDK of the bridge (`ccBridge.ts`) stops each click on an
 * `a[href]` in the capture phase, and posts `nav.open` on the nonce channel for a
 * click of the viewer. This shim only stops a click that no listener stopped first.
 * It posts nothing, because the SDK has no `cc.nav` (L1b D7, links_only). The parent
 * routes an in-app href only (`isInAppPath`), and refuses each other href.
 * Fence: `frameRuntime.test.ts`.
 */
import type { AnchorHTMLAttributes, MouseEvent, Ref } from "react";

type Href = string | { pathname?: string | null; search?: string | null; hash?: string | null };

export type KitLinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> & {
  href: Href;
  ref?: Ref<HTMLAnchorElement>;
  /** The props of Next that a plain anchor has no use for. The shim drops them. */
  prefetch?: unknown;
  replace?: unknown;
  scroll?: unknown;
  shallow?: unknown;
  passHref?: unknown;
  legacyBehavior?: unknown;
  locale?: unknown;
};

/**
 * Stop the click, so the link never moves the frame. The capture listener of the
 * screen SDK posts `nav.open` for the click of the viewer (L1b D7). `href` stays in
 * the signature for the call site of the link.
 */
export function openThroughParent(event: Pick<MouseEvent, "defaultPrevented" | "preventDefault">, href: string): void {
  void href;
  if (event.defaultPrevented) return;
  event.preventDefault();
}

function hrefText(href: Href): string {
  if (typeof href === "string") return href;
  return `${href.pathname ?? ""}${href.search ?? ""}${href.hash ?? ""}`;
}

export default function KitLink({
  href,
  prefetch: _prefetch,
  replace: _replace,
  scroll: _scroll,
  shallow: _shallow,
  passHref: _passHref,
  legacyBehavior: _legacy,
  locale: _locale,
  onClick,
  ...rest
}: KitLinkProps) {
  void [_prefetch, _replace, _scroll, _shallow, _passHref, _legacy, _locale];
  const to = hrefText(href);
  return (
    <a
      {...rest}
      href={to}
      onClick={(e) => {
        onClick?.(e);
        openThroughParent(e, to);
      }}
    />
  );
}
