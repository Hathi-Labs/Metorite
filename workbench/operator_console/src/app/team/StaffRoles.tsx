"use client";

// Our staff while the role super admin is on: a role with four choices, and the
// customers of a person (OPC-ID-9c). `Staff.tsx` is the screen of before it.
//
// The Console says what the reader may do (`may_write`, `may_scope`).

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send, type Sent } from "@/lib/send";
import {
  ROLE_CHOICES,
  SUPER,
  addBody,
  addPersonBlocked,
  customersWords,
  holdsAll,
  roleIcon,
  runStaff,
  staffDraft,
  staffLanded,
  staffSteps,
  type StaffDraft,
} from "@/lib/staffEdit";
import { capital, filterStaff, staffRefusal, staffState, type Customer, type StaffList, type StaffRow } from "@/lib/staffList";
import { Acts, Button, IconButton } from "../ui/Button";
import { Choice, Picker } from "../ui/Choice";
import { Drawer } from "../ui/Drawer";
import { Field, Filter } from "../ui/Form";
import { Icon } from "../ui/Icon";
import { Dialog } from "../ui/Dialog";
import { Bar } from "../ui/Layout";
import { Stamp } from "../ui/Stamp";
import { Status, Toned } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";
import { Deactivate, Reactivate, ReasonField, type Form } from "./Staff";
import s from "./team.module.css";

const COLS = [
  { label: "Person" },
  { label: "Role" },
  { label: "Customers" },
  { label: "State" },
  { label: "Changed by" },
  { label: "Acts", quiet: true, num: true },
];

type Open = { act: "add" } | { act: "edit" | "away" | "back"; row: StaffRow };

function Role({ role }: { role: string }) {
  const icon = roleIcon(role);
  return (
    <span className={s.role}>
      {icon && <Icon name={icon} />}
      {capital(role)}
    </span>
  );
}

export default function StaffRoles({ list, orgs }: { list: StaffList; orgs: Customer[] | null }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Open | null>(null);
  const close = () => setOpen(null);
  const rows = list.operators;
  const mine = (r: StaffRow) => r.id === list.me;
  const shown = filterStaff(rows, query);

  const done = (got: Sent<unknown>): string | null => {
    if (!got.ok) return staffRefusal(got.status, got.error);
    router.refresh();
    return null;
  };

  return (
    <>
      <Bar>
        <Filter label="Filter staff" value={query} onChange={setQuery} />
        {list.may_write && (
          <Button kind="main" icon="add" end onClick={() => setOpen({ act: "add" })}>
            Add person
          </Button>
        )}
      </Bar>
      <Table label="Staff" cols={COLS} empty={shown.length > 0 ? null : rows.length > 0 ? "No match" : "No staff yet"}>
        {shown.map((r) => {
          const state = staffState(r);
          const active = r.status === "active";
          // The own row opens too, and it says why it cannot change.
          const edit = active && list.may_write ? () => setOpen({ act: "edit", row: r }) : undefined;
          return (
            <Row key={r.id} onOpen={edit}>
              <Cell>
                <Name onClick={edit}>{r.email}</Name>
                {mine(r) && <span className={s.you}>You</span>}
              </Cell>
              <Cell>
                <Role role={r.role} />
              </Cell>
              <Cell>
                {customersWords(r)}
                {/* The choice is saved, and the person still sees all. */}
                {r.customer_scope === "assigned" && !list.scope_enforced && <Toned tone="warn">, not in force</Toned>}
              </Cell>
              <Cell tip={state.tip}>
                <Status tone={state.tone}>{state.text}</Status>
              </Cell>
              <Cell>
                <Stamp kind="operator" id={r.email} short />
              </Cell>
              <Cell num>
                {list.may_write && (
                  <Acts>
                    {edit ? (
                      <IconButton icon="edit" label={`Edit, ${r.email}`} onClick={edit} />
                    ) : (
                      <IconButton icon="resume" label={`Give access back, ${r.email}`} onClick={() => setOpen({ act: "back", row: r })} />
                    )}
                  </Acts>
                )}
              </Cell>
            </Row>
          );
        })}
      </Table>
      {open?.act === "add" && (
        <AddPerson list={list} orgs={orgs} done={done} onClose={close} />
      )}
      {open?.act === "edit" &&
        (mine(open.row) ? (
          <Own row={open.row} asks={list.may_scope ? "super admin" : "admin"} onClose={close} />
        ) : (
          <Edit key={open.row.id} row={open.row} list={list} orgs={orgs} onAway={() => setOpen({ act: "away", row: open.row })} onClose={close} />
        ))}
      {open?.act === "away" && <Deactivate row={open.row} word="Take access away" done={done} onClose={close} />}
      {open?.act === "back" && <Reactivate row={open.row} word="Give access back" done={done} onClose={close} />}
    </>
  );
}

function Own({ row, asks, onClose }: { row: StaffRow; asks: string; onClose: () => void }) {
  return (
    <Drawer title={row.email} sub="You" onClose={onClose}>
      <section className={s.part}>
        <h2>Role</h2>
        <Role role={row.role} />
        <Toned tone="muted">Nobody changes their own role. Ask another {asks}.</Toned>
      </section>
      <section className={s.part}>
        <h2>Customers</h2>
        <span>{row.customers?.length ? row.customers.map((c) => c.name).join(", ") : customersWords(row)}</span>
      </section>
      <Stamp kind="operator" id={row.email} />
    </Drawer>
  );
}

const ALL = [
  { value: "all", label: "All customers" },
  { value: "some", label: "Only these" },
];
const pickOf = (c: Customer) => ({ value: c.slug, label: c.name });

/** All customers, or only these. The same part adds a person and edits one. */
function Customers({
  d,
  set,
  orgs,
  enforced,
  disabled,
}: {
  d: StaffDraft;
  set: (d: StaffDraft) => void;
  /** Null: the list of customers did not load. */
  orgs: Customer[] | null;
  enforced: boolean;
  disabled?: boolean;
}) {
  const top = d.role === SUPER;
  const all = holdsAll(d);
  return (
    <div className={s.part}>
      <Choice label="Customers" options={ALL} value={all ? "all" : "some"} onChange={(v) => set({ ...d, all: v === "all" })} disabled={disabled || top} />
      {top && <Toned tone="muted">A super admin has all customers.</Toned>}
      {!all && (
        <fieldset className={s.plain} disabled={disabled}>
          <Picker
            label="Add a customer"
            placeholder="Add a customer"
            all={(orgs ?? []).map(pickOf)}
            chosen={d.customers.map(pickOf)}
            onChange={(next) => set({ ...d, customers: next.map((p) => ({ slug: p.value, name: p.label })) })}
          />
        </fieldset>
      )}
      {!all && orgs === null && <Toned tone="danger">The customers did not load.</Toned>}
      {!all && orgs !== null && d.customers.length === 0 && <Toned tone="warn">No customer yet. They see none.</Toned>}
      {!all && !enforced && <Toned tone="warn">Not in force yet. They still see all.</Toned>}
    </div>
  );
}

function AddPerson({ list, orgs, done, onClose }: Form & { list: StaffList; orgs: Customer[] | null }) {
  const [email, setEmail] = useState("");
  const [d, setD] = useState<StaffDraft>({ role: "viewer", all: true, customers: [] });
  const mayScope = list.may_scope === true;
  return (
    <Dialog
      title="Add person"
      line="No mail is sent. Tell them to sign in."
      act={{
        label: "Add",
        icon: "add",
        blocked: addPersonBlocked(list.operators, email),
        run: async () => done(await send("/api/operator/operators", "POST", addBody(email, d, mayScope))),
      }}
      onClose={onClose}
    >
      <Field label="Work email" type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
      {/* The first super admin is a person who signed in before. */}
      <Choice label="Role" options={ROLE_CHOICES.filter((c) => c.value !== SUPER || mayScope)} value={d.role} onChange={(role) => setD({ ...d, role })} />
      {mayScope && <Customers d={d} set={setD} orgs={orgs} enforced={list.scope_enforced === true} />}
    </Dialog>
  );
}

function Edit({
  row,
  list,
  orgs,
  onAway,
  onClose,
}: {
  row: StaffRow;
  list: StaffList;
  /** Null: the list of customers did not load. */
  orgs: Customer[] | null;
  onAway: () => void;
  onClose: () => void;
}) {
  const router = useRouter();
  const [was, setWas] = useState<StaffDraft>(() => staffDraft(row));
  const [d, setD] = useState<StaffDraft>(was);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  /** No clear answer came, or another person changed the row. What is on screen
   *  is old, so no Save. */
  const [lost, setLost] = useState(false);
  const steps = staffSteps(row.id, d, was, list.may_scope === true, reason);
  const dirty = steps.length > 0 && !lost;
  const off = busy || lost;

  async function save() {
    if (busy || !dirty) return;
    setBusy(true);
    setRefused(null);
    const out = await runStaff(steps, send);
    setBusy(false);
    if (out.saved.length > 0) setWas(staffLanded(was, d, out.saved));
    // After a refusal too: another person can have changed the row.
    router.refresh();
    setLost(out.stale);
    if (out.error === null) onClose();
    else setRefused(out.error);
  }

  return (
    <Drawer
      title={row.email}
      dirty={dirty}
      busy={busy}
      onClose={onClose}
      foot={
        <>
          <Button kind="away" disabled={off || dirty} title={dirty ? "Save first" : undefined} onClick={onAway}>
            Take access away
          </Button>
          <Button kind="main" icon="confirm" disabled={busy || !dirty} title={lost ? "Open it again" : dirty ? undefined : "Nothing changed"} onClick={save}>
            Save
          </Button>
        </>
      }
    >
      {refused && (
        <p className={s.refused} role="alert">
          {refused}
        </p>
      )}
      <Choice label="Role" options={ROLE_CHOICES} value={d.role} onChange={(role) => setD({ ...d, role })} disabled={off} />
      {list.may_scope ? (
        <Customers d={d} set={setD} orgs={orgs} enforced={list.scope_enforced === true} disabled={off} />
      ) : (
        <div className={s.part}>
          <h2>Customers</h2>
          <span>{customersWords(row)}</span>
          <Toned tone="muted">Only a super admin gives customers.</Toned>
        </div>
      )}
      {dirty && <ReasonField value={reason} onChange={setReason} />}
      <Stamp kind="operator" id={row.email} />
    </Drawer>
  );
}
