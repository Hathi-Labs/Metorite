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
import { Filter } from "../ui/Form";
import { Icon } from "../ui/Icon";
import { Bar } from "../ui/Layout";
import { Stamp } from "../ui/Stamp";
import { Status, Toned } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";
import { Add, Deactivate, Reactivate, ReasonField } from "./Staff";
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
              <Cell>{customersWords(r)}</Cell>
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
        <Add
          rows={rows}
          done={done}
          onClose={close}
          title="Add person"
          line="No mail is sent. They see all customers at first."
          // The first super admin is a person who signed in before.
          pick={(role, set) => (
            <Choice label="Role" options={ROLE_CHOICES.filter((c) => c.value !== SUPER || list.may_scope)} value={role} onChange={set} />
          )}
        />
      )}
      {open?.act === "edit" &&
        (mine(open.row) ? (
          <Own row={open.row} onClose={close} />
        ) : (
          <Edit key={open.row.id} row={open.row} list={list} orgs={orgs} onAway={() => setOpen({ act: "away", row: open.row })} onClose={close} />
        ))}
      {open?.act === "away" && <Deactivate row={open.row} word="Take access away" done={done} onClose={close} />}
      {open?.act === "back" && <Reactivate row={open.row} word="Give access back" done={done} onClose={close} />}
    </>
  );
}

function Own({ row, onClose }: { row: StaffRow; onClose: () => void }) {
  return (
    <Drawer title={row.email} sub="You" onClose={onClose}>
      <section className={s.part}>
        <h2>Role</h2>
        <Role role={row.role} />
        <Toned tone="muted">Nobody changes their own role. Ask another super admin.</Toned>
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
  const steps = staffSteps(row.id, d, was, list.may_scope === true, reason);
  const dirty = steps.length > 0;
  const top = d.role === SUPER;
  const all = holdsAll(d);

  async function save() {
    if (busy || !dirty) return;
    setBusy(true);
    setRefused(null);
    const out = await runStaff(steps, send);
    setBusy(false);
    if (out.saved.length > 0) {
      setWas(staffLanded(was, d, out.saved));
      router.refresh();
    }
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
          <Button kind="away" disabled={busy || dirty} title={dirty ? "Save first" : undefined} onClick={onAway}>
            Take access away
          </Button>
          <Button kind="main" icon="confirm" disabled={busy || !dirty} title={dirty ? undefined : "Nothing changed"} onClick={save}>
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
      <Choice label="Role" options={ROLE_CHOICES} value={d.role} onChange={(role) => setD({ ...d, role })} disabled={busy} />
      {list.may_scope ? (
        <div className={s.part}>
          <Choice
            label="Customers"
            options={ALL}
            value={all ? "all" : "some"}
            onChange={(v) => setD({ ...d, all: v === "all" })}
            disabled={busy || top}
          />
          {top && <Toned tone="muted">A super admin has all customers.</Toned>}
          {!all && (
            <fieldset className={s.plain} disabled={busy}>
              <Picker
                label="Add a customer"
                placeholder="Add a customer"
                all={(orgs ?? []).map(pickOf)}
                chosen={d.customers.map(pickOf)}
                onChange={(next) => setD({ ...d, customers: next.map((p) => ({ slug: p.value, name: p.label })) })}
              />
            </fieldset>
          )}
          {!all && orgs === null && <Toned tone="danger">The customers did not load.</Toned>}
          {!all && orgs !== null && d.customers.length === 0 && <Toned tone="warn">No customer yet. They see none.</Toned>}
          {!all && !list.scope_enforced && <Toned tone="warn">Not in force yet. They still see all.</Toned>}
        </div>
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
