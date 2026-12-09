/**
 * DELETE /api/calendar/connections/[id] -> gateway `DELETE /tasks/calendar/connections/{id}`
 * (WS-CAL CE-10c).
 *
 * PATCH /api/calendar/connections/[id] -> gateway `PATCH /tasks/calendar/connections/{id}`
 * (CE-10c follow-up): the switch "Show my Metorite tasks", `{push_tasks: boolean}`. CE-10e: the tick
 * list, `{calendars: [{id: string, on: boolean}]}` (1 to 50 rows). A body holds one or both keys. The
 * route refuses any other key, any other type and a body over 16 KB with a 400. The gateway checks
 * each calendar id against the stored list.
 *
 * Disconnect one calendar. The id must be a UUID before it enters the gateway path. The route
 * refuses a request from another site (`sameOrigin`). The status passes through, so a 404 stays 404.
 */
import { NextRequest, NextResponse } from "next/server";

import { isConnectionId } from "@/app/calendar/lib/calendarIds";
import { sameOrigin } from "@/lib/accountsServer";
import { proxyToGateway } from "@/lib/gateway";
import { refuseUnsafePath } from "@/lib/gatewayPath";

export const dynamic = "force-dynamic";

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<Response> {
  const { id } = await params;
  const refused = refuseUnsafePath([id]);
  if (refused) return refused;
  if (!isConnectionId(id)) return NextResponse.json({ detail: "Invalid connection id." }, { status: 400 });
  if (!sameOrigin(req)) return NextResponse.json({ detail: "cross_origin" }, { status: 403 });
  try {
    return await proxyToGateway(`/tasks/calendar/connections/${id}`, { method: "DELETE" });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}

const MAX_BODY_BYTES = 16_384;
const MAX_TICKS = 50;

type Tick = { id: string; on: boolean };

/** The clean body, or null when the body is not one this route forwards. */
function cleanSettings(body: unknown): { push_tasks?: boolean; calendars?: Tick[] } | null {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  const b = body as Record<string, unknown>;
  const keys = Object.keys(b);
  if (keys.length === 0 || keys.some((k) => k !== "push_tasks" && k !== "calendars")) return null;
  const out: { push_tasks?: boolean; calendars?: Tick[] } = {};
  if ("push_tasks" in b) {
    if (typeof b.push_tasks !== "boolean") return null;
    out.push_tasks = b.push_tasks;
  }
  if ("calendars" in b) {
    const list = b.calendars;
    if (!Array.isArray(list) || list.length === 0 || list.length > MAX_TICKS) return null;
    const ticks: Tick[] = [];
    for (const t of list) {
      if (!t || typeof t !== "object" || Array.isArray(t)) return null;
      const r = t as Record<string, unknown>;
      if (Object.keys(r).some((k) => k !== "id" && k !== "on")) return null;
      if (typeof r.id !== "string" || !r.id || r.id.length > 1024 || typeof r.on !== "boolean") return null;
      ticks.push({ id: r.id, on: r.on });
    }
    out.calendars = ticks;
  }
  return out;
}

export async function PATCH(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
): Promise<Response> {
  const { id } = await params;
  const refused = refuseUnsafePath([id]);
  if (refused) return refused;
  if (!isConnectionId(id)) return NextResponse.json({ detail: "Invalid connection id." }, { status: 400 });
  if (!sameOrigin(req)) return NextResponse.json({ detail: "cross_origin" }, { status: 403 });
  const text = await req.text().catch(() => "");
  if (text.length > MAX_BODY_BYTES) return NextResponse.json({ detail: "Body too large." }, { status: 400 });
  let body: unknown = null;
  try {
    body = JSON.parse(text);
  } catch {
    /* falls to the refusal below */
  }
  const clean = cleanSettings(body);
  if (!clean) {
    return NextResponse.json(
      { detail: "Send {push_tasks: true or false} and/or {calendars: [{id, on}]}." },
      { status: 400 },
    );
  }
  try {
    return await proxyToGateway(`/tasks/calendar/connections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(clean),
    });
  } catch {
    return NextResponse.json({ detail: "Gateway unreachable." }, { status: 502 });
  }
}
