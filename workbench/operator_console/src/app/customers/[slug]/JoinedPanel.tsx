import type { MemberRow } from "@/lib/format";
import { joinSplit } from "@/lib/provision";
import { chipClass } from "@/lib/tone";

// A long address wraps, so a phone still shows the state beside it.
const WRAP = { overflowWrap: "anywhere" } as const;

/**
 * Who joined, and who waits (SGN-8, `signin_and_joining.md` §4.6). Read-only:
 * the acts on a person stay in the Members panel below it.
 *
 * It draws the roster that the page read already, so it adds no request. It
 * says what its source is, because the billing registry is not the app: it
 * marks an owner active at the create, before the first sign-in.
 */
export default function JoinedPanel({
  members,
  membersError,
}: {
  members: MemberRow[];
  /** Why the roster is empty, or null when it arrived. */
  membersError: string | null;
}) {
  const { joined, waiting } = joinSplit(members);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Who joined, who waits</h2>
        <p>
          From the billing registry, not from the app. An owner reads as joined
          from the create, before the first sign-in. A person who is in the app
          can still read as invited here.
        </p>
      </div>
      {membersError ? (
        <p className="muted">{membersError}</p>
      ) : joined.length + waiting.length === 0 ? (
        <p className="muted">
          Nobody joined and nobody waits. No person of this customer can sign in.
        </p>
      ) : (
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>
                  Joined {joined.length} · Waits {waiting.length}
                </th>
                <th>State</th>
              </tr>
            </thead>
            <tbody>
              {waiting.map((w) => (
                <tr key={w.email}>
                  <td style={WRAP}>{w.email}</td>
                  <td>
                    <span className={chipClass("warn")}>{w.why}</span>
                  </td>
                </tr>
              ))}
              {joined.map((email) => (
                <tr key={email}>
                  <td style={WRAP}>{email}</td>
                  <td>
                    <span className={chipClass("ok")}>Joined</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
