/**
 * POST /api/agent-machines/in-use
 *
 * Sets one machine to "Not in use", or takes it back (MCAP-6b,
 * `agent_coordination.md` §3.12.19). It proxies the same path of the gateway.
 * The gateway decides who may do it, from the session and never from this
 * request. With `AGENT_MACHINE_STATE_ORGS` off it answers 404.
 */
import { NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, gatewayFetch, requireIdentity } from "@/lib/gateway";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

/** The only text that a failed call sends to the browser. */
export const MACHINE_UNCHANGED = "The machine did not change.";

export async function POST(req: Request) {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/agent-machines/in-use`, {
      method: "POST",
      headers: { ...(await gatewayHeaders()), "Content-Type": "application/json" },
      body: await req.text(),
      signal: AbortSignal.timeout(15_000),
    });
    const body = await res.arrayBuffer();
    // A 204 takes no body, and the constructor refuses one.
    if (body.byteLength === 0) return new NextResponse(null, { status: res.status });
    return new NextResponse(body, {
      status: res.status,
      headers: fileHeaders({ "Content-Type": res.headers.get("content-type") ?? "application/json" }),
    });
  } catch {
    // A fixed line: the error text can hold the address of the gateway.
    return NextResponse.json({ detail: { message: MACHINE_UNCHANGED } }, { status: 502 });
  }
}
