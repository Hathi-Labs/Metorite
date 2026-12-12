"use client";

/**
 * The logo of a Studio app (STU-LOGO, task 5588): the picture when the app has
 * one, else the icon tile that the card drew before. `AppsGallery` and the IDE
 * bar draw it, and the All apps store may import it. It is the ONE export: no
 * app draws its own logo.
 *
 * The picture reserves its space (`size-*`), so a slow load moves nothing. A
 * picture that fails to load gives way to the tile. The tile takes its colour
 * from the name, as the IDE bar did (`categoricalAccent`).
 * Fence: `PackageLogo.test.tsx`.
 */
import { useState } from "react";

import Icon from "@/components/Icon";
import { categoricalAccent } from "@/lib/categorical";
import { logoUrl } from "@/lib/studio/logoApi";

export type PackageLogoSize = "sm" | "md" | "lg";

/** The box and the glyph of each size. The picture is 64 px for sm and md, and 256 px for lg. */
const SIZES: Record<PackageLogoSize, { box: string; radius: string; glyph: number; px: 64 | 256; edge: number }> = {
  sm: { box: "size-5", radius: "rounded-md", glyph: 12, px: 64, edge: 20 },
  md: { box: "size-9", radius: "rounded-lg", glyph: 16, px: 64, edge: 36 },
  lg: { box: "size-16", radius: "rounded-xl", glyph: 28, px: 256, edge: 64 },
};

export interface PackageLogoProps {
  /** The package id. */
  pkg: string;
  /** The stamp of the logo (`manifest.logo`), or none. */
  stamp?: string | null;
  /** The name of the app. It sets the tile colour and the alt text. */
  name: string;
  size?: PackageLogoSize;
  /** The icon of the tile when there is no picture. */
  icon?: string;
  /** The colour classes of the tile, for a surface that keeps its own. The default is the accent of the name. */
  tile?: string;
  className?: string;
}

export function PackageLogo({ pkg, stamp, name, size = "md", icon = "Boxes", tile, className = "" }: PackageLogoProps) {
  const dims = SIZES[size];
  const src = logoUrl(pkg, stamp, dims.px);
  // The failed stamp, so a new stamp gets a new try.
  const [failed, setFailed] = useState<string | null>(null);
  if (src && failed !== stamp) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- the gateway serves a private PNG that next/image cannot reach
      <img
        src={src} alt={`${name} logo`} width={dims.edge} height={dims.edge}
        data-package-logo={pkg} loading="lazy"
        onError={() => setFailed(stamp ?? null)}
        className={`${dims.box} ${dims.radius} shrink-0 border border-border object-cover ${className}`}
      />
    );
  }
  return (
    <span
      aria-hidden data-package-logo-fallback={pkg}
      className={`inline-flex ${dims.box} ${dims.radius} shrink-0 items-center justify-center border ${tile ?? categoricalAccent(name).chip} ${className}`}
    >
      <Icon name={icon} size={dims.glyph} />
    </span>
  );
}

export default PackageLogo;
