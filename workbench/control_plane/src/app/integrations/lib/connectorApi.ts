// ── The pairing client of the console (LNK-4) ─────────────────────────────
//
// Both calls go through the BFF at /api/integrations/connectors/pair/*. A
// refusal throws `PairError` with the words of `connectorPairing.ts`.

import {
  approveFailure,
  lookupFailure,
  parseLookup,
  type ApproveBody,
  type ApproveDetail,
  type Failure,
  type Lookup,
} from "./connectorPairing";

export class PairError extends Error {
  failure: Failure;
  status: number;
  constructor(failure: Failure, status: number) {
    super(failure.text);
    this.name = "PairError";
    this.failure = failure;
    this.status = status;
  }
}

function retryAfter(res: Response): number | null {
  const n = Number(res.headers.get("Retry-After"));
  return Number.isFinite(n) && n > 0 ? n : null;
}

async function post(path: "lookup" | "approve", body: unknown): Promise<Response> {
  return fetch(`/api/integrations/connectors/pair/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
}

async function detailOf(res: Response): Promise<ApproveDetail | null> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  const d = body?.detail;
  return d && typeof d === "object" ? (d as ApproveDetail) : null;
}

export async function lookupPairing(userCode: string): Promise<Lookup> {
  const res = await post("lookup", { user_code: userCode });
  if (!res.ok) {
    const detail = await detailOf(res);
    throw new PairError(lookupFailure(res.status, detail?.code ?? null, retryAfter(res)), res.status);
  }
  const lookup = parseLookup(await res.json().catch(() => null));
  if (!lookup) throw new PairError(lookupFailure(502, null, null), 502);
  return lookup;
}

export interface Approved {
  connector_id: string;
  name: string;
  status: string;
}

export async function approvePairing(body: ApproveBody): Promise<Approved> {
  const res = await post("approve", body);
  if (!res.ok) {
    throw new PairError(approveFailure(res.status, await detailOf(res), retryAfter(res)), res.status);
  }
  const json = (await res.json().catch(() => ({}))) as Partial<Approved>;
  return {
    connector_id: String(json.connector_id ?? ""),
    name: String(json.name ?? body.name),
    status: String(json.status ?? "needs_reconnect"),
  };
}
