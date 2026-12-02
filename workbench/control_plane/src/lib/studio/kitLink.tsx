/**
 * `next/link` in the frame build of the kit (L4 pin 4, task 4784).
 *
 * The code frame of a custom screen has no Next router. So the frame build
 * (`frameRuntime.ts`) resolves `next/link` to this file, and a link of a kit block
 * draws as a plain `<a>` with the same classes. The app never imports this file.
 * Fence: `frameRuntime.test.ts`.
 */
import type { AnchorHTMLAttributes, Ref } from "react";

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
  ...rest
}: KitLinkProps) {
  void [_prefetch, _replace, _scroll, _shallow, _passHref, _legacy, _locale];
  return <a {...rest} href={hrefText(href)} />;
}
