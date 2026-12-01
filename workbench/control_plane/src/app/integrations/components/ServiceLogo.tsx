"use client";

/**
 * The logo of one service: the one logo of Integrations. The API keys view and
 * the catalog cards (INT-UX, §3.10.2) both draw it.
 *
 * It asks the vendor's own mark from public favicon hosts, in turn. When each
 * one fails, it draws the icon that the caller names.
 */

import React, { useState } from "react";

import Icon from "@/components/Icon";

const KNOWN_DOMAINS: Record<string, string> = {
  "zoho-crm":        "zoho.com",
  "apollo":          "apollo.io",
  "google-maps":     "google.com",
  "instantly":       "instantly.ai",
  "gmail-oauth":     "mail.google.com",
  "microsoft-oauth": "outlook.office.com",
  "whatsapp":        "whatsapp.com",
  "smtp":            "",
  "github":          "github.com",
  "serpapi":         "serpapi.com",
  "apify":           "apify.com",
  "anymailfinder":   "anymailfinder.com",
  "google-sheets":   "sheets.google.com",
};

/** Direct logo URLs for services where domain-based favicon/clearbit heuristics fail.
 *  These are official or reliable CDN-hosted SVG/PNG logos. */
const KNOWN_LOGOS: Record<string, string> = {
  // Google services — the favicon for mail.google.com returns the generic Google "G",
  // so we use Gmail's own static icon.
  "gmail-oauth":   "https://ssl.gstatic.com/ui/v1/icons/mail/rfr/gmail.ico",
  // Microsoft / Outlook
  "microsoft-oauth": "https://outlook.live.com/favicon.ico",
};

function logoUrls(domain: string): string[] {
  if (!domain) return [];
  return [
    `https://www.google.com/s2/favicons?domain=${domain}&sz=128`,
    `https://logo.clearbit.com/${domain}`,
    `https://icons.duckduckgo.com/ip3/${domain}.ico`,
  ];
}

export default function ServiceLogo({
  service, label, domain, size = "md", fallbackIcon = "Puzzle", fallbackClass = "text-muted-foreground",
}: {
  service?: string;
  label: string;
  domain?: string;
  size?: "sm" | "md" | "lg";
  fallbackIcon?: string;
  fallbackClass?: string;
}) {
  // 1) Direct known logo (bypasses domain heuristics for Gmail, Outlook, etc.)
  const knownLogo = service ? KNOWN_LOGOS[service] : undefined;
  // 2) Domain-based fallbacks (Google favicons → Clearbit → DuckDuckGo)
  const resolvedDomain = KNOWN_DOMAINS[service ?? ""] ?? domain ?? "";
  const domainUrls = logoUrls(resolvedDomain);
  // Combine: try the known logo first, then domain-based fallbacks
  const urls = knownLogo ? [knownLogo, ...domainUrls] : domainUrls;

  const [urlIdx, setUrlIdx] = useState(0);
  const px = size === "sm" ? 24 : size === "lg" ? 40 : 32;
  const currentUrl = urls[urlIdx];

  if (currentUrl) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={currentUrl} alt={label} onError={() => setUrlIdx((i) => i + 1)}
        width={px} height={px} className="object-contain rounded shrink-0" />
    );
  }
  return <Icon name={fallbackIcon} size={px} className={`${fallbackClass} shrink-0`} />;
}
