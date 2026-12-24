/**
 * The one relay of the Salesforce mirror routes (MIR-2a). `route.ts`,
 * `sync/route.ts` and `include/route.ts` (MIR-2c) call it, so the redirect rule and the refusal codes live in
 * one place. The cases are in `route.test.ts`.
 */
import { NextResponse } from "next/server";
import { gatewayFetch, gatewayHeaders } from "@/lib/gateway";

export const NO_STORE = { "Cache-Control": "no-store" };
const CODE = /^[a-z0-9_]{1,40}$/;

export function refuse(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

/** The short code of a refusal, never the gateway's own text. */
export function refusalCode(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && CODE.test(detail)) return detail;
  if (status === 404) return "not_available";
  return "failed";
}

/** Relay one call of the mirror routes. A redirect is a 502. */
export async function relay(
  url: string,
  method: "GET" | "POST" | "DELETE" | "PUT",
  json?: unknown,
): Promise<NextResponse> {
  let res: Response;
  try {
    res = await gatewayFetch(url, {
      method,
      headers: json === undefined ? await gatewayHeaders() : { ...(await gatewayHeaders()), "Content-Type": "application/json" },
      ...(json === undefined ? {} : { body: JSON.stringify(json) }),
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    return refuse("unreachable", 502);
  }
  if (res.type === "opaqueredirect" || res.status === 0 || (res.status >= 300 && res.status < 400)) {
    return refuse("failed", 502);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) return refuse(refusalCode(body, res.status), res.status);
  return NextResponse.json(body ?? {}, { status: res.status, headers: NO_STORE });
}
