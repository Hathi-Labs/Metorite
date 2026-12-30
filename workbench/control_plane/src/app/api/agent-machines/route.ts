/**
 * GET /api/agent-machines
 *
 * Proxies the machine record (SW-77b, `GET /agent-machines` on the gateway) to
 * the Agents map (MCAP-3, `agent_coordination.md` §3.12.19). The browser talks
 * to the Next server, which holds the session and forwards an authenticated
 * request, as the Projects proxy does. Nothing here points the browser at api.*.
 *
 * The gateway decides who sees which machine, from the session and never from
 * this request. With `AGENT_BOX_HEALTH_ORGS` off the gateway answers 404, and
 * this route relays that 404 so the map hides the Machines button.
 */
import { NextResponse } from "next/server";
import { GATEWAY_URL, gatewayHeaders, gatewayFetch, requireIdentity } from "@/lib/gateway";
import { fileHeaders } from "@/lib/fileHeaders";

export const dynamic = "force-dynamic";

/** The only text that a failed read sends to the browser. */
export const MACHINES_UNREADABLE = "The machines could not be read.";

export async function GET() {
  const me = await requireIdentity();
  if (me instanceof NextResponse) return me;
  try {
    const res = await gatewayFetch(`${GATEWAY_URL}/agent-machines`, {
      method: "GET",
      headers: await gatewayHeaders(),
      signal: AbortSignal.timeout(15_000),
    });
    const body = await res.arrayBuffer();
    if (body.byteLength === 0) return new NextResponse(null, { status: res.status });
    return new NextResponse(body, {
      status: res.status,
      headers: fileHeaders({ "Content-Type": res.headers.get("content-type") ?? "application/json" }),
    });
  } catch {
    // A fixed line: the error text can hold the address of the gateway.
    return NextResponse.json({ detail: MACHINES_UNREADABLE }, { status: 502 });
  }
}
