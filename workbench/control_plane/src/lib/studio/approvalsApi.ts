/**
 * The client of the approval routes (WS-STU J2b-4b). One thin layer over
 * `/api/studio/*`, the BFF proxy of the gateway `/studio` routes of J2b-1.
 *
 *   GET  /api/studio/approvals?state=pending
 *   GET  /api/studio/approvals/{id}/versions/{n}   (SBX-6d: the code of one version)
 *   POST /api/studio/packages/{id}/versions/{n}/approval/approve
 *   POST /api/studio/packages/{id}/versions/{n}/approval/reject
 *   POST /api/studio/packages/{id}/versions/{n}/approval/account   (CONN-2: the account of the company)
 *
 * A reject takes no body, so it sends no reason. An approve sends a body only
 * for a code version: `{files_sha256}` of the files that the page showed
 * (CE-4a). The store compares it only for a version of screen or module
 * files, and ignores it for a tool version. A tool version needs no compare:
 * no statement updates the files of an `app_versions` row, so the files of
 * a (package, version) pair never change. It sends no identity
 * and no org. The proxy and the gateway take those from the session. Every
 * call answers a value and never throws. The detail is the server's own
 * sentence, unchanged.
 */
import type { AccountPick, PendingApproval, ToolReview } from "./approvalsModel";

export type ApprovalReply<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; detail: string; code?: string };

/** The server's sentence: `detail` as a string, or `detail.message` of a 409 or 422. */
export function refusalOf(body: unknown, status: number): { detail: string; code?: string } {
  const b = body as { detail?: unknown; error?: unknown } | null;
  const raw = b?.detail ?? b?.error;
  if (typeof raw === "string" && raw) return { detail: raw };
  if (raw && typeof raw === "object") {
    const o = raw as { message?: unknown; code?: unknown };
    if (typeof o.message === "string" && o.message) {
      return { detail: o.message, code: typeof o.code === "string" ? o.code : undefined };
    }
  }
  return { detail: `The request failed (${status}).` };
}

async function send<T>(request: () => Promise<Response>): Promise<ApprovalReply<T>> {
  let res: Response;
  try {
    res = await request();
  } catch {
    return { ok: false, status: 0, detail: "The server did not answer. Try again." };
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) return { ok: false, status: res.status, ...refusalOf(body, res.status) };
  return { ok: true, status: res.status, data: body as T };
}

export interface ApprovalList {
  state: string;
  approvals: PendingApproval[];
  truncated: boolean;
  /** CONN-2: approved versions whose account waits. Absent while the server switch is off. */
  account_approvals?: PendingApproval[];
  accounts_truncated?: boolean;
}

export interface ReviewAnswer {
  package_id: string;
  version: number;
  review_status: string;
}

export function listApprovals(): Promise<ApprovalReply<ApprovalList>> {
  return send(() => fetch("/api/studio/approvals?state=pending", { cache: "no-store" }));
}

/** The files, the scopes, the packages and the last runs of one pending version (SBX-6c route). */
export function readToolVersion(packageId: string, version: number): Promise<ApprovalReply<ToolReview>> {
  return send(() =>
    fetch(`/api/studio/approvals/${encodeURIComponent(packageId)}/versions/${version}`, { cache: "no-store" }),
  );
}

/** Approve one version. *filesSha256* is the hash of the files that the page showed, for a code version. */
export function approveVersion(
  packageId: string,
  version: number,
  filesSha256?: string,
): Promise<ApprovalReply<ReviewAnswer>> {
  return send(() =>
    fetch(`/api/studio/packages/${encodeURIComponent(packageId)}/versions/${version}/approval/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      ...(filesSha256 ? { body: JSON.stringify({ files_sha256: filesSha256 }) } : {}),
    }),
  );
}

/**
 * Approve the account that one version reads with (CONN-2). A version with no
 * files that still waits is approved by the same call. A version with files is
 * not: the server refuses the call, so {@link approveRow} approves its code
 * first. The pick holds the `consent_id` on screen, so a connect after that gives a 409
 * `account_changed`. *filesSha256* is as for {@link approveVersion}.
 */
export function approveAccount(
  packageId: string,
  version: number,
  pick: AccountPick,
  filesSha256?: string,
): Promise<ApprovalReply<ReviewAnswer>> {
  return send(() =>
    fetch(`/api/studio/packages/${encodeURIComponent(packageId)}/versions/${version}/approval/account`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...pick, ...(filesSha256 ? { files_sha256: filesSha256 } : {}) }),
    }),
  );
}

/** What {@link approveRow} did. *versionDone*: the call approved a version that waited, whatever *reply* says. */
export interface ApproveOutcome {
  reply: ApprovalReply<ReviewAnswer>;
  versionDone: boolean;
}

/**
 * Approve one row of the list: the version, and each account of *picks* (CONN-2).
 *
 * The account route never approves code. So a version that waits and holds files
 * (*filesSha256* is the hash on screen) takes two steps: its code, then its
 * accounts. A later step can fail after an earlier one passed. The version is
 * then approved, and the list names it as one whose account waits.
 * *versionDone* tells the page, so it never says that nothing occurred.
 */
export async function approveRow(
  row: Pick<PendingApproval, "package_id" | "version" | "account_only">,
  picks: readonly AccountPick[],
  filesSha256?: string,
): Promise<ApproveOutcome> {
  const waits = row.account_only !== true;
  let versionDone = false;
  if (picks.length === 0 || (waits && filesSha256)) {
    const reply = await approveVersion(row.package_id, row.version, filesSha256);
    if (!reply.ok || picks.length === 0) return { reply, versionDone: reply.ok };
    versionDone = true;
  }
  let reply: ApprovalReply<ReviewAnswer> | null = null;
  for (const pick of picks) {
    reply = await approveAccount(row.package_id, row.version, pick, filesSha256);
    if (!reply.ok) break;
    versionDone = versionDone || waits;
  }
  return { reply: reply as ApprovalReply<ReviewAnswer>, versionDone };
}

export function rejectVersion(packageId: string, version: number): Promise<ApprovalReply<ReviewAnswer>> {
  return send(() =>
    fetch(`/api/studio/packages/${encodeURIComponent(packageId)}/versions/${version}/approval/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    }),
  );
}
