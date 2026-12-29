/**
 * The mail domain that the sign-up form offers its reader (SGN-5, task 6618).
 *
 * Spec: `project-docs/specs/signin_and_joining.md` §3.1 step 5. The gateway
 * decides it (`GET /signup/domain-offer`): the flags, and the one list of public
 * mail domains. So this side holds no flag and no list that can go stale.
 *
 * `null` draws no line. A gateway that is down, slow or older also gives `null`:
 * the line is an extra, and it never stops a person from making a company.
 */
import { GATEWAY_URL, gatewayFetch, gatewayHeaders } from "@/lib/gateway";

const ANSWER_MS = 3_000;

export async function domainOffer(): Promise<string | null> {
  try {
    const res = await gatewayFetch(
      `${GATEWAY_URL}/signup/domain-offer`,
      { headers: await gatewayHeaders(), cache: "no-store", signal: AbortSignal.timeout(ANSWER_MS) },
      { retry: false },
    );
    if (!res.ok) return null;
    const body = (await res.json()) as { domain?: unknown } | null;
    return typeof body?.domain === "string" && body.domain !== "" ? body.domain : null;
  } catch {
    return null;
  }
}
