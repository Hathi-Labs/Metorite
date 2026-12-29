import { cookies } from "next/headers";

import {
  IDENTITY_FLAG,
  passphraseFallbackEnabled,
  providerLabel,
  signinProvider,
  usesSessions,
} from "@/lib/identity";
import { directorySigninEnabled, emailCodeConfig } from "@/lib/otp";
import { START_PATH, googleConfig, tokenSource } from "@/lib/googleSignin";
import { signInPlace } from "@/lib/brand";
import { passkeyMissing, passkeyWord, setupFor, setupTicket } from "@/lib/passkeySignin";
import { Button } from "../ui/Button";
import { Notice } from "../ui/Layout";
import CodeIn from "./CodeIn";
import EmailCodeForm from "./EmailCodeForm";
import InterimForm from "./InterimForm";
import PasskeyIn from "./PasskeyIn";
import PasskeySetup from "./PasskeySetup";
import SignIn from "./SignIn";
import s from "./login.module.css";

export const dynamic = "force-dynamic";

// Sign-in — WS-31 CP-12g. Two paths, chosen by `OPERATOR_IDENTITY_ENABLED`.
//
// ⚠️ **A SERVER component on purpose.** The Supabase project URL is read here
// and only the finished authorize link reaches the browser. That avoids a
// `NEXT_PUBLIC_` variable, which would be a second place the same value lives
// and a second thing to keep in step.

//: Where Supabase sends the operator after the directory has answered. The
//: token comes back in the URL FRAGMENT, which a server never sees — so the
//: callback is a client page that reads it and posts it to the BFF.
//:
//: ⚠️ This exact URL must be on the project's redirect allowlist. Supabase
//: refuses anything else, which is correct and is why it is owner work (H-54).
const CALLBACK_PATH = "/login/callback";

// ⚠️ **The provider slug is NOT written here** (D70). `signinProvider()` is the
// one place that answers "which directory does this deployment use", and the
// Console reads the same variable server-side. Two opinions would mean a button
// that sends the operator to Google while the Console still demands an Entra
// `tid`, which refuses everybody.
function authorizeUrl(origin: string, provider: string): string | null {
  const base = (process.env.OPERATOR_SUPABASE_URL ?? "").trim();
  if (!base) return null;
  const redirect = `${origin}${CALLBACK_PATH}`;
  return (
    `${base.replace(/\/$/, "")}/auth/v1/authorize` +
    `?provider=${encodeURIComponent(provider)}` +
    `&redirect_to=${encodeURIComponent(redirect)}`
  );
}

/** The page with `OPERATOR_PASSKEY_SIGNIN` on (OPC-PK-2b): a passkey, or a code
 *  and then a passkey. With a wrong word it says so, and it never goes back to
 *  the old sign-in by itself. */
async function PasskeyLogin({ error, code }: { error?: string; code: boolean }) {
  const missing = passkeyMissing();
  const jar = await cookies();
  // A ticket with no address cannot say whose passkey it is, so it opens no step.
  const setup = missing.length === 0 && setupTicket(jar) !== null && setupFor(jar) !== "";
  // The emergency way in (R-7). On a box with no staff sessions it is the one door.
  const passphrase = !setup && (!usesSessions() || passphraseFallbackEnabled());
  return (
    <SignIn title={setup ? "One more step" : undefined}>
      {error && <Notice tone="danger">{error}</Notice>}
      {missing.length > 0 && (
        <Notice>
          Sign-in is not configured on this deployment. Check{" "}
          {missing.map((name, i) => (
            <span key={name}>
              {i > 0 && ", "}
              <code>{name}</code>
            </span>
          ))}
          .
        </Notice>
      )}
      {missing.length === 0 && (setup ? <PasskeySetup email={setupFor(jar)} /> : code ? <CodeIn /> : <PasskeyIn />)}
      {passphrase && (
        <>
          {missing.length === 0 && <div className={s["or-rule"]}>or</div>}
          <InterimForm main={missing.length > 0} focus={false} />
          <p className={s.note}>For an emergency only. Each use raises an alarm.</p>
        </>
      )}
      <p className={s.note}>Staff only. An admin adds you. Customers use {signInPlace()}.</p>
    </SignIn>
  );
}

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ origin?: string; error?: string; use?: string }>;
}) {
  const params = await searchParams;
  if (passkeyWord() !== "off") return PasskeyLogin({ error: params.error, code: params.use === "code" });

  if (!usesSessions()) {
    return (
      <SignIn>
        <InterimForm main />
        <p className={s.note}>Staff only. Customers use {signInPlace()}.</p>
      </SignIn>
    );
  }

  // `OPERATOR_CONSOLE_ORIGIN` rather than a guess from headers: a forwarded
  // host header is caller-controlled, and building a redirect target out of
  // one is how an open redirect happens.
  const origin = (process.env.OPERATOR_CONSOLE_ORIGIN ?? "").trim();
  const provider = signinProvider();
  const label = providerLabel();
  // ⚠️ **A button that cannot open is worse than no button.** Until the owner
  // configures the provider in Supabase, offering it sends the reader to an
  // error they will read as their own mistake. `OPERATOR_DIRECTORY_SIGNIN=0`
  // takes it off the page, and it defaults ON so no other box changes.
  //
  // ⚠️ **AROH-5: the token source picks the link** (`lib/googleSignin.ts`).
  // `supabase`, the default, builds the Supabase authorize link exactly as
  // before. `google` sends the reader to this server's own start route, which
  // runs the OAuth code flow with no Supabase. An unknown value offers no
  // button, and the Console refuses it with a 503.
  const source = tokenSource();
  const directoryHref =
    source === "google"
      ? googleConfig()
        ? START_PATH
        : null
      : source === "supabase" && origin
        ? authorizeUrl(origin, provider)
        : null;
  const href = directorySigninEnabled() ? directoryHref : null;

  // The D71.3 fallback. `null` whenever the form could not work, so the page
  // shows nothing rather than a box that mails nobody. `otp.ts` says why, and
  // it REFUSES a key that is not publishable — that check is what keeps a
  // mispasted `service_role` key off a public login page.
  const emailCode = emailCodeConfig();

  // ⛔ **The back door — CP-12k, OFF by default.** §8 done-when 29 says one
  // door at a time, and it still holds on every box that does not set this.
  // The owner turned it on after an agent flipped the identity flag onto a
  // box where nothing could sign in, and recovery needed shell access.
  const fallback = passphraseFallbackEnabled();

  // A real boolean, not the error string: JSX renders a truthy string, so
  // `params.error && …` in the guard would print the message a second time.
  // ⚠️ A reader who can still use the code form is NOT stranded, so the
  // recovery note stays off. It returns the moment neither door works.
  const stranded = (!href && !emailCode) || Boolean(params.error);

  return (
    <SignIn>
      {params.error && <Notice tone="danger">{params.error}</Notice>}

      {href && (
        <Button kind="main" href={href}>
          Sign in with {label}
        </Button>
      )}

      {/* ⚠️ **The code form sits BESIDE the directory button, never instead of
          it** (D71.4). The directory is the strong door, and the code is for a
          person with no account there. A page with only the code would quietly
          move every operator onto the weaker method. */}
      {emailCode && (
        <>
          {href && <div className={s["or-rule"]}>or</div>}
          <EmailCodeForm url={emailCode.url} anonKey={emailCode.anonKey} callback={emailCode.callback} main={!href} />
        </>
      )}

      {/* Fails closed and names the missing values, because the person who
          reads this is the one who can set them. */}
      {!href && !emailCode && (
        <Notice>
          Sign-in is not configured on this deployment.{" "}
          {source === "google" ? (
            <>
              Set <code>OPERATOR_GOOGLE_CLIENT_ID</code>, <code>OPERATOR_GOOGLE_CLIENT_SECRET</code> and{" "}
              <code>OPERATOR_CONSOLE_ORIGIN</code>. Then allow the callback URL in the OAuth client.
            </>
          ) : (
            <>
              Set <code>OPERATOR_SUPABASE_URL</code> and <code>OPERATOR_CONSOLE_ORIGIN</code>. Then allow the callback
              URL in Supabase.
            </>
          )}
        </Notice>
      )}

      {/* ⛔ The BACK DOOR, and it is a real form. With the fallback on, `POST
          /api/operator/session` accepts a `secret` again, so the form works. It
          is the same component that the interim path uses. */}
      {fallback && (
        <>
          <div className={s["or-rule"]}>or</div>
          <InterimForm main={!href && !emailCode} />
          <p className={s.note}>
            This passphrase is a BACKUP. It admits everybody and names nobody. Turn{" "}
            <code>OPERATOR_PASSPHRASE_FALLBACK</code> off when email sign-in works.
          </p>
        </>
      )}

      {/* The way back, for a person who has no door.
          ⚠️ **This is TEXT, and never a second door.** `usesSessions()` picks
          ONE path, and the gate refuses the passphrase while the flag is on (§8
          done-when 29). A passphrase box here would answer 400 on submit. */}
      {stranded && !fallback && (
        <p className={s.note}>
          Cannot get in? Unset <code>{IDENTITY_FLAG}</code> and restart the console. The staff passphrase then works.
        </p>
      )}

      {/* An account in the directory is not enough, on purpose. */}
      <p className={s.note}>Staff only. An admin adds you. Customers use {signInPlace()}.</p>
    </SignIn>
  );
}
