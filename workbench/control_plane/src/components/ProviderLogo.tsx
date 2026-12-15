/**
 * The logo of a sign-in provider, on its "Continue with …" button (task 6341).
 *
 * Each logo is the provider's own mark in its own colours, as the provider's
 * button rules ask: the four-colour Google "G" (Google Identity, "Sign in with
 * Google" branding guidelines) and the four squares of Microsoft (Microsoft
 * identity platform, sign-in branding guidelines). A brand mark keeps its
 * colours under every accent and in both modes, or it stops being the mark.
 * So the fills are literals, and this file is a `COLOR_EXCEPTIONS` entry of
 * `lib/theme/conformance.test.ts`.
 *
 * The logo picks by the provider id, never by our own brand. It is decoration
 * beside a label that names the provider, so it is hidden from assistive
 * technology.
 */
import type { ConfiguredProvider } from "@/authPosture";

export function ProviderLogo({ id, size = 18 }: { id: ConfiguredProvider["id"]; size?: number }) {
  if (id === "google") {
    return (
      <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
        <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
        <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
        <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
        <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
      </svg>
    );
  }
  if (id === "microsoft-entra-id") {
    return (
      <svg width={size} height={size} viewBox="0 0 21 21" aria-hidden="true" focusable="false">
        <rect x="1" y="1" width="9" height="9" fill="#F25022" />
        <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
        <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
        <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
      </svg>
    );
  }
  return null;
}
