import {
  ConsoleUnconfigured,
  provisionOrg,
  readOperatorSession,
  type ConsoleResult,
  type Deps,
} from "@/lib/console";
import { OWN_REFUSAL } from "@/lib/memberRemove";
import {
  homeDeployment,
  mayProvision,
  provisionBothPlanes,
  readProvisionForm,
  refusalWordsOf,
  type ProvisionForm,
  type TenantOutcome,
} from "@/lib/provision";
import { askTicket, withTicket } from "@/lib/operatorTicket";
import { gate, json, proxyToConsole, readJsonBody, relay } from "@/lib/route";
import {
  checkTenantProvision,
  provisionTenantOrg,
  tenantDoorConfigured,
  TenantDoorUnconfigured,
} from "@/lib/tenantDoor";
import { readWhoami } from "@/lib/whoami";

export const dynamic = "force-dynamic";

// POST /api/operator/provision → Console POST /orgs/provision (the operator
// create-a-customer arm). The body ({slug, name, owner_email, deployment_label,
// gstin?, billing_state?, core_seats?}) is forwarded to the Console, which is
// the authority on every refusal: 400 (missing deployment_label under the
// operator scheme), 404 (unknown label), 409 (already placed on another
// deployment). `proxyToConsole` gates on staff and relays the Console's status +
// JSON verbatim, so the operator token stays server-side and a refusal stays a
// refusal.
//
// ── Both planes (SGN-8, task 6621), behind OPERATOR_PROVISION_BOTH_PLANES ───
//
// With the flag OFF, the line below runs and nothing else, as before. With it
// ON, one act writes the registry AND the company in the app. The order is the
// contract, and `route.test.ts` pins it:
//
//   0. The form names another deployment than this console's own? Then its
//      gateway is not the one that our tenant door reaches. The route writes
//      the Console only, and the answer says so (`tenant.state: elsewhere`).
//      With no own label set, every deployment is another one.
//   1. The tenant door must be configured. Else 503, and nothing is touched.
//   2. Console `GET /operators/session`: the caller's rank (EDITOR). It comes
//      before the check, because the check says if an address is in use.
//   3. Gateway `.../provision?check=true`: the app's no-write check. Any
//      refusal, or no answer, stops the route with NOTHING changed.
//   4. Console `POST /orgs/provision`: the registry. A refusal stops here.
//   5. Gateway `.../provision`: the company. It is idempotent, so a 5xx or no
//      answer gets one more try. `created: false` is a success, because the
//      bootstrap sweep of the box can win the race.
//
// 🔴 **After step 4 the answer is ALWAYS a 200 with the Console's body.** That
// body holds the minted organization key, and the key exists nowhere else. An
// error status here would lose it for good. So a failed step 5 is
// `tenant: {state: "pending", reason}` in a 200, and each try has a deadline.
export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  if (!provisionBothPlanes()) return proxyToConsole((d) => provisionOrg(body, d));

  const admitted = await gate();
  if (!admitted.ok) return admitted.refusal;
  // The CALLER's session, forwarded to every Console call, so the audit row
  // names a person.
  const d = { authToken: admitted.authToken };

  const parsed = readProvisionForm(body);
  if (!parsed.ok) return own(400, parsed.error);
  const { form } = parsed;
  // The four fields go to both planes with the same trim.
  const create = { ...(body as Record<string, unknown>), ...form };

  try {
    const home = homeDeployment();
    if (form.deployment_label !== home) {
      return withTenant(await provisionOrg(create, d), {
        state: "elsewhere",
        reason:
          `This console cannot reach the app of the server ${form.deployment_label}. ` +
          "That server must make the company itself.",
      });
    }
    if (!tenantDoorConfigured()) return own(503, DOOR_UNCONFIGURED);

    const session = await readOperatorSession(d);
    if (session.status !== 200) return relay(session);
    const who = readWhoami(parseOr(session.body));
    if (who === null) {
      return own(502, "the Console's session read gave a shape this console cannot read");
    }
    const refusal = mayProvision(who);
    if (refusal !== null) return own(403, refusal);

    const check = await answer(() => checkTenantProvision(form.slug, form));
    if (!said(check, (b) => b.eligible === true)) {
      const refused = check.status >= 400 && check.status < 500;
      return json(refused ? check.status : 502, {
        error: `${sentence(refusalWordsOf(check.body))} This create changed nothing.`,
        refused_by: "tenant",
      });
    }

    const registry = await provisionOrg(create, d);
    if (registry.status !== 200) return relay(registry);
    return withTenant(registry, await makeCompany(form, d));
  } catch (e) {
    if (e instanceof ConsoleUnconfigured) {
      return own(503, "customer console is not configured");
    }
    if (e instanceof TenantDoorUnconfigured) return own(503, DOOR_UNCONFIGURED);
    throw e;
  }
}

const DOOR_UNCONFIGURED =
  "the gateway operator door is not configured — set the gateway URL, " +
  "internal token and operator-door token in the console's server env. " +
  "Nothing was created.";

//: How long one call of the app may take. The key of the Console waits behind
//: it, so a gateway that hangs must not hold the answer. Three calls fit under
//: the 60 seconds after which a proxy cuts the request.
const DOOR_DEADLINE_MS = 10_000;

/** The gateway writes some refusals with no full stop. */
const sentence = (words: string) => (/[.!?]$/.test(words) ? words : `${words}.`);

function own(status: number, error: string): Response {
  return json(status, { error, refused_by: OWN_REFUSAL });
}

function parseOr(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

/** Did the app answer 200 with the words that we wait for? A proxy can answer
 *  200 with an HTML page, and that is not a yes. */
function said(r: ConsoleResult, yes: (body: Record<string, unknown>) => boolean): boolean {
  const body = r.status === 200 ? parseOr(r.body) : null;
  return typeof body === "object" && body !== null && yes(body as Record<string, unknown>);
}

/** Run one call of the app. A throw or a late answer reads as a 502. */
async function answer(call: () => Promise<ConsoleResult>): Promise<ConsoleResult> {
  const silent: ConsoleResult = {
    status: 502,
    body: JSON.stringify({ detail: "The app did not answer." }),
  };
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      call(),
      new Promise<ConsoleResult>((done) => {
        timer = setTimeout(() => done(silent), DOOR_DEADLINE_MS);
      }),
    ]);
  } catch (e) {
    if (e instanceof TenantDoorUnconfigured) throw e;
    return silent;
  } finally {
    clearTimeout(timer);
  }
}

/** Step 5. It never throws, because the caller holds the minted key. */
async function makeCompany(form: ProvisionForm, d: Deps): Promise<TenantOutcome> {
  // The ask is inside the deadline of its try. It comes after the create,
  // because before that the Console has no such customer.
  const once = async (): Promise<ConsoleResult> => {
    const asked = await askTicket({ org_slug: form.slug, act: "organization_provision" }, d);
    if (!asked.ok) return { status: asked.status, body: JSON.stringify({ detail: asked.error }) };
    return withTicket(asked.ticket, (...door) => provisionTenantOrg(form.slug, ...door));
  };
  try {
    let door = await answer(once);
    if (door.status >= 500) door = await answer(once);
    if (said(door, (b) => typeof b.created === "boolean")) return { state: "made" };
    return { state: "pending", reason: sentence(refusalWordsOf(door.body)) };
  } catch {
    return { state: "pending", reason: "The app did not answer." };
  }
}

/** The Console's 200 body with `tenant` beside its fields. Any other answer
 *  goes back as it came, and so does a body that is not an object: a key in a
 *  text we cannot read must still reach the operator. */
function withTenant(registry: ConsoleResult, tenant: TenantOutcome): Response {
  const body = parseOr(registry.body);
  if (registry.status !== 200 || typeof body !== "object" || body === null) {
    return relay(registry);
  }
  return json(200, { ...body, tenant });
}
