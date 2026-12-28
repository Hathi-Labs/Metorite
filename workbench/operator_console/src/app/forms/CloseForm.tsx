"use client";

// Paste a public link, see whose form it is, say why, and take it down (task
// 5900). It holds no credential. The rules are in `lib/formClose.ts`.

import { useRef, useState, type FormEvent } from "react";

import { post, refusalOf } from "@/lib/answer";
import { brand } from "@/lib/brand";
import {
  answerLost,
  closeBlocked,
  closeSays,
  parseBody,
  readFound,
  readState,
  REASON_MAX,
  type Answer,
  type FoundForm,
} from "@/lib/formClose";
import { statusWords } from "@/lib/lifecycle";
import styles from "../customers.module.css";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Form";
import { Notice } from "../ui/Layout";
import { Cell, Name, Row, Table } from "../ui/Table";

type Result = { ok: boolean; text: string } | null;
/** The form that a link opened, with the link that opened it. */
type Found = FoundForm & { link: string };

/** The answer as `formClose.ts` reads it: no status means that nobody knows. */
async function call(path: string, body: unknown): Promise<Answer> {
  const a = await post(path, body);
  return a.status === undefined ? { status: null, body: refusalOf(a) } : { status: a.status, body: parseBody(a.text) };
}

export default function CloseForm() {
  const [link, setLink] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState(false);
  // The newest link. An answer to an older one shows nothing.
  const newest = useRef("");

  /** 🔴 Another link is another form. Nothing of the last one stays, so the act
   *  can never reach a form that is not the one of the box. */
  function changeLink(next: string) {
    newest.current = next;
    setLink(next);
    setFound(null);
    setReason("");
    setResult(null);
  }

  async function find(e: FormEvent) {
    e.preventDefault();
    const asked = link;
    if (busy || !asked.trim()) return;
    setBusy(true);
    setFound(null);
    setResult(null);
    const a = await call("/api/operator/forms/find", { link: asked });
    setBusy(false);
    if (newest.current !== asked) return;
    const form = a.status === 200 ? readFound(a.body) : null;
    if (form) setFound({ ...form, link: asked.trim() });
    else setResult({ ok: false, text: refusal(a) });
  }

  async function close(): Promise<string | null> {
    if (!found) return null;
    const target = { org_slug: found.slug, form_id: found.form_id };
    const a = await call("/api/operator/forms/close", { ...target, reason });
    let state = null;
    if (answerLost(a)) {
      // 🔴 A lost answer does not say if the form is down. Read what it is now.
      const now = await call("/api/operator/forms/state", target);
      state = now.status === 200 ? readState(now.body) : null;
    }
    const said = closeSays(found, a, state);
    if (!said.ok) return said.text;
    changeLink("");
    setResult(said);
    return null;
  }

  return (
    <>
      <form className={styles.find} onSubmit={find}>
        <Field
          label="Public link"
          value={link}
          placeholder={`https://${brand().forms_host}/f/`}
          onChange={(e) => changeLink(e.target.value)}
        />
        <Button type="submit" icon="search" disabled={busy || !link.trim()}>
          Find
        </Button>
      </form>
      <div className={styles.result}>
        {result && <Notice tone={result.ok ? "ok" : "danger"}>{result.text}</Notice>}
      </div>
      {found && (
        <Table label="The form" cols={[{ label: "Form" }, { label: "Customer" }, { label: "State" }, { label: "Acts", quiet: true, num: true }]}>
          <Row>
            <Cell tip={found.link}>
              <Name>{found.form || "No name"}</Name>
            </Cell>
            <Cell>
              <a href={`/customers/${encodeURIComponent(found.slug)}`}>{found.organization || found.slug}</a>
            </Cell>
            <Cell>{statusWords({ slug: found.slug, status: found.status })}</Cell>
            <Cell num>
              <Button icon="cancel" onClick={() => setClosing(true)}>
                Take down
              </Button>
            </Cell>
          </Row>
        </Table>
      )}
      {closing && found && (
        <Dialog
          title="Take the form down?"
          target={`${found.form || "No name"}, ${found.organization}`}
          line="Permanent. Nobody can open this form again."
          act={{ label: "Take down", icon: "cancel", danger: true, blocked: closeBlocked(reason), run: close }}
          onClose={() => setClosing(false)}
        >
          <Field
            label="Reason"
            hint="The company reads it."
            value={reason}
            maxLength={REASON_MAX}
            onChange={(e) => setReason(e.target.value)}
          />
        </Dialog>
      )}
    </>
  );
}

const refusal = (a: Answer): string => {
  const b = a.body as { error?: unknown; detail?: unknown } | string | null;
  if (typeof b === "string") return b || "No answer.";
  const said = b?.error ?? b?.detail;
  return typeof said === "string" ? said : `The answer was ${a.status}.`;
};
