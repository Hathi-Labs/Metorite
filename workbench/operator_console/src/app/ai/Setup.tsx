// The open setup steps, above the table until all are done. Each line opens
// the thing that it names.

import type { AiCatalog } from "@/lib/contract";
import type { OrgRow } from "@/lib/format";
import { goLiveSteps, isOpen } from "@/lib/golive";
import { Status } from "../ui/Status";
import s from "./ai.module.css";

export default function Setup({ catalog, orgs }: { catalog: AiCatalog; orgs?: OrgRow[] }) {
  const steps = goLiveSteps(catalog, orgs).filter((x) => x.state !== "info");
  const open = steps.filter(isOpen);
  if (open.length === 0) return null;
  return (
    <section className={s.setup} aria-label="Setup">
      <h2>
        Setup<span>{steps.length - open.length} of {steps.length}</span>
      </h2>
      <ul>
        {open.map((x) => (
          <li key={x.key}>
            <a href={x.href} data-tip={x.detail}>
              <Status tone={x.state === "todo" ? "danger" : "warn"}>{x.title}</Status>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
