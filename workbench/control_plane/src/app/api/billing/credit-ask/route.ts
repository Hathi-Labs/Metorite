/**
 * BFF: a member asks the admins of the company to get credits (task 7139).
 *
 * browser → this route → gateway `POST /billing/credit-ask` → the Console, which
 * keeps one ask a day for each member. The request carries no body.
 */
import { billingAsk } from "../_gateway";

export const dynamic = "force-dynamic";

export async function POST(): Promise<Response> {
  return billingAsk("/billing/credit-ask", {});
}
