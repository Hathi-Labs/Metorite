/**
 * BFF: an admin asks for more credits (task 7139). It charges and adds nothing.
 *
 * browser → this route → gateway `POST /billing/credit-request` → the Console.
 * The gateway decides who is an admin, and it takes the number of credits only.
 */
import { billingAsk } from "../_gateway";

export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  const sent = (await request.json().catch(() => null)) as { credits?: unknown } | null;
  return billingAsk("/billing/credit-request", { credits: Number(sent?.credits) });
}
