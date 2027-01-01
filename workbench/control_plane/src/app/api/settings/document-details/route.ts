/**
 * GET /api/settings/document-details — the company details that a quote prints
 * PUT /api/settings/document-details — replace them
 *
 * Spec: `project-docs/specs/organization_identity.md` §4a (OI-6a, task 7092).
 *
 * The gateway decides everything: the flag (404), the right (403), the organization
 * of the form (409), each field (422), the version (412) and a fault (503). This route relays the status and
 * the body as they are. ⚠️ Do not add a default for a failed GET, as the
 * branding route has: an empty form that an admin saves wipes the details.
 *
 * `X-Expected-Organization` is what the PAGE says about its form. ⚠️ The relay never
 * fills it: a save that names no organization is refused by the gateway.
 *
 * The body and the answer hold a bank account. So nothing here logs them, and
 * the answer carries `no-store`.
 */

import { NextRequest, NextResponse } from "next/server";

import { readCapped } from "@/lib/compileGuards";
import { NoIdentityError, proxyToGateway, requireIdentity, unauthenticated } from "@/lib/gateway";

export const dynamic = "force-dynamic";

const GATEWAY_PATH = "/settings/document-details";

/** The cap of the gateway (`routes/document_details.py`, `MAX_BODY_BYTES`). */
const MAX_BODY_BYTES = 128 * 1024;

/** The headers of a save that the gateway reads. */
const PASSED = ["If-Match", "X-Expected-Organization"];

const NO_STORE = { "Cache-Control": "no-store" };

const refuse = (status: number, code: string, message: string) =>
  NextResponse.json({ detail: { code, message } }, { status, headers: NO_STORE });

async function relay(init: RequestInit): Promise<Response> {
  try {
    const res = await proxyToGateway(GATEWAY_PATH, init);
    res.headers.set("Cache-Control", "no-store");
    return res;
  } catch (err) {
    if (err instanceof NoIdentityError) return unauthenticated();
    return refuse(503, "gateway_unreachable", "The server did not answer. Try again in a few seconds.");
  }
}

export async function GET(): Promise<Response> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  return relay({ signal: AbortSignal.timeout(8_000) });
}

export async function PUT(req: NextRequest): Promise<Response> {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  const body = await readCapped(req, MAX_BODY_BYTES);
  if (body === null) {
    return refuse(413, "body_too_large", "The details are too long. Make the texts shorter, then save again.");
  }
  const headers: Record<string, string> = {};
  for (const name of PASSED) {
    const value = req.headers.get(name);
    if (value) headers[name] = value;
  }
  return relay({
    method: "PUT",
    body,
    headers,
    signal: AbortSignal.timeout(20_000),
  });
}
