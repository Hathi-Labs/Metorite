import { redirect } from "next/navigation";

import { staffSession } from "@/lib/session";
import Shell, { Unconfigured } from "../Shell";
import CloseForm from "./CloseForm";

export const dynamic = "force-dynamic";

// "Public forms" (task 5900). Every customer's web forms share one host, so
// one bad page can get the host blocked for all of them. This page takes ONE
// form down, and the customer's other forms stay up.

export default async function FormsPage() {
  const gate = await staffSession();
  if (!gate.configured) return <Unconfigured />;
  if (!gate.ok) redirect("/login");
  return (
    <Shell
      title="Public forms"
      lede="Take one bad form down. The customer's other forms stay up."
      origin="live"
    >
      <CloseForm />
    </Shell>
  );
}
