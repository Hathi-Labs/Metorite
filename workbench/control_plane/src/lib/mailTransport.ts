/**
 * AROH-6 (task 4243) — which transport sends this deployment's mail.
 *
 * Spec: `docs/aroh_gcp_plan.md` §6. Fence: `mailTransport.test.ts`.
 *
 * `MAIL_TRANSPORT` picks it. Unset or `resend` is Resend, through
 * `resendSender` of `lib/emailOtp.ts`, which stays where it is. `smtp` is an
 * SMTP relay. The Aroh deployment uses the Google Workspace relay, which knows
 * the sender by the IP address of the VM. So this transport takes **no
 * password**, and there is none to store.
 *
 * Server only. The SMTP library must never reach a client bundle, so this is a
 * module of its own and `emailOtp.ts` does not import it.
 *
 * ⚠️ TLS is required for every host but the loopback ones. A code that signs a
 * member in must not cross a network in clear text. Loopback is for a local
 * sink in a test or on a developer's machine.
 */
import nodemailer from "nodemailer";

import {
  type EmailOtpEnv,
  type ResendSender,
  isMailTransportConfigured,
  mailTransportKind,
  resendSender,
  smtpPort,
} from "@/lib/emailOtp";

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "::1", "localhost"]);

/** One address and nothing else: no list, no display name, no line break. */
const ONE_ADDRESS = /^[^\s@,;:<>()[\]"\\]+@[^\s@,;:<>()[\]"\\]+$/;

export interface SmtpConfig {
  host: string;
  port: number;
  /** The name of the EHLO greeting. */
  heloName?: string;
}

/** The connection options of one SMTP send. Exported so a test reads them. */
export function smtpOptions(config: SmtpConfig) {
  const implicitTls = config.port === 465;
  return {
    host: config.host,
    port: config.port,
    secure: implicitTls,
    requireTLS: !implicitTls && !LOOPBACK_HOSTS.has(config.host),
    name: config.heloName,
    // The invite route and the sign-in wait for the send, so each step ends.
    connectionTimeout: 10_000,
    greetingTimeout: 10_000,
    socketTimeout: 30_000,
    disableFileAccess: true,
    disableUrlAccess: true,
  };
}

/** A sender over SMTP. Fails closed: a refusal of the server throws. */
export function smtpSender(config: SmtpConfig): ResendSender {
  return async (args) => {
    if (!ONE_ADDRESS.test(args.to)) {
      throw new Error("SMTP send refused: the recipient is not one address");
    }
    const transport = nodemailer.createTransport(smtpOptions(config));
    try {
      await transport.sendMail({
        from: args.from,
        to: { name: "", address: args.to },
        subject: args.subject,
        text: args.text,
        html: args.html,
      });
    } finally {
      transport.close();
    }
  };
}

/**
 * The greeting name. The Google relay can refuse a greeting of `localhost` or
 * of a bare machine name, so the default is the domain of the sender.
 */
export function heloName(env: EmailOtpEnv): string | undefined {
  const set = (env.MAIL_SMTP_HELO_NAME ?? "").trim();
  if (set) return set;
  return /@([A-Za-z0-9.-]+)>?\s*$/.exec(env.EMAIL_OTP_FROM ?? "")?.[1];
}

/** The sender of this deployment. Every caller of transactional mail uses it. */
export function mailSender(env: EmailOtpEnv): ResendSender {
  const kind = mailTransportKind(env);
  if (kind === "resend") return resendSender(String(env.RESEND_API_KEY ?? ""));
  const port = smtpPort(env);
  if (kind === "smtp" && port !== null && isMailTransportConfigured(env)) {
    return smtpSender({
      host: (env.MAIL_SMTP_HOST ?? "").trim(),
      port,
      heloName: heloName(env),
    });
  }
  return async () => {
    throw new Error("No mail transport is configured (MAIL_TRANSPORT)");
  };
}
