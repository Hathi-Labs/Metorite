import { redirect } from "next/navigation";

import { staffSession } from "@/lib/session";
import { Legacy } from "../ui/Legacy";
import Page, { Unconfigured } from "../ui/Page";
import { SectionTabs } from "../ui/Tabs";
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
    <Page title="Customers" origin="live">
      <SectionTabs section="customers" current="/forms" />
      <Legacy>
        <CloseForm />
      </Legacy>
    </Page>
  );
}
