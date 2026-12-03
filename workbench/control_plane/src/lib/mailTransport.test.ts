/**
 * AROH-6 (task 4243) — the mail transport setting and the SMTP sender.
 *
 * Every send here goes to a sink in this process, on a loopback address. No
 * test sends mail to a real person or opens a connection to another host.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { type AddressInfo, type Server, createServer } from "node:net";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  type EmailOtpEnv,
  isEmailOtpConfigured,
  isEmailOtpProviderReady,
  mailTransportKind,
  sendOtpEmail,
  smtpPort,
} from "@/lib/emailOtp";
import { isInviteEmailConfigured, sendInviteEmail } from "@/lib/inviteEmail";
import { heloName, mailSender, smtpOptions } from "@/lib/mailTransport";

interface Received {
  helo: string;
  from: string;
  to: string[];
  data: string;
}

/** A minimal SMTP server. It offers no TLS and no auth. */
function sink(rejectRecipient = false) {
  const received: Received[] = [];
  let connections = 0;
  const server: Server = createServer((socket) => {
    connections += 1;
    let buffer = "";
    let inData = false;
    let mail: Received = { helo: "", from: "", to: [], data: "" };
    const say = (line: string) => socket.write(`${line}\r\n`);
    socket.on("error", () => {});
    socket.on("data", (chunk) => {
      buffer += chunk.toString("utf-8");
      for (let at = buffer.indexOf("\r\n"); at >= 0; at = buffer.indexOf("\r\n")) {
        const line = buffer.slice(0, at);
        buffer = buffer.slice(at + 2);
        if (inData) {
          if (line === ".") {
            inData = false;
            received.push(mail);
            say("250 queued");
          } else mail.data += `${line}\n`;
          continue;
        }
        const verb = line.split(/[ :]/)[0].toUpperCase();
        if (verb === "EHLO" || verb === "HELO") {
          mail = { helo: line.slice(5), from: "", to: [], data: "" };
          say("250 sink");
        } else if (verb === "MAIL") {
          mail.from = /<(.*)>/.exec(line)?.[1] ?? "";
          say("250 ok");
        } else if (verb === "RCPT") {
          if (rejectRecipient) say("550 no such user");
          else {
            mail.to.push(/<(.*)>/.exec(line)?.[1] ?? "");
            say("250 ok");
          }
        } else if (verb === "DATA") {
          inData = true;
          say("354 go");
        } else if (verb === "QUIT") {
          say("221 bye");
          socket.end();
        } else if (verb === "STARTTLS") say("502 not implemented");
        else say("250 ok");
      }
    });
    say("220 sink ready");
  });
  return {
    received,
    connections: () => connections,
    listen: (host = "127.0.0.1") =>
      new Promise<number>((resolve) => {
        server.listen(0, host, () => resolve((server.address() as AddressInfo).port));
      }),
    close: () => new Promise<void>((resolve) => server.close(() => resolve())),
  };
}

const FROM = "Aroh <no-reply@aroh.example>";
const smtpEnv = (port: number, host = "127.0.0.1"): EmailOtpEnv => ({
  EMAIL_OTP_ENABLED: "true",
  MAIL_TRANSPORT: "smtp",
  MAIL_SMTP_HOST: host,
  MAIL_SMTP_PORT: String(port),
  EMAIL_OTP_FROM: FROM,
});

describe("the transport setting", () => {
  it("is Resend when unset, so Metorite is unchanged", () => {
    expect(mailTransportKind({})).toBe("resend");
    expect(mailTransportKind({ MAIL_TRANSPORT: "resend" })).toBe("resend");
    expect(mailTransportKind({ MAIL_TRANSPORT: "smtp" })).toBe("smtp");
    // Case and spaces do not matter, as for OBJECT_STORE_BACKEND.
    expect(mailTransportKind({ MAIL_TRANSPORT: " SMTP " })).toBe("smtp");
    expect(mailTransportKind({ MAIL_TRANSPORT: "Resend" })).toBe("resend");
    // The old gate: the flag and the key, with no MAIL_ name at all.
    expect(isEmailOtpConfigured({ EMAIL_OTP_ENABLED: "true", RESEND_API_KEY: "re_x" })).toBe(true);
  });

  it("opens no mail path for an unknown value, even with a Resend key", () => {
    for (const value of ["smpt", "gmail", "true"]) {
      const env = { ...smtpEnv(587), MAIL_TRANSPORT: value, RESEND_API_KEY: "re_x" };
      expect(mailTransportKind(env)).toBeNull();
      expect(isEmailOtpConfigured(env)).toBe(false);
      expect(isInviteEmailConfigured({ ...env, MEMBER_INVITE_EMAIL_ENABLED: "true" })).toBe(false);
    }
  });

  it("makes both ready checks need the SMTP host, port and sender", () => {
    const ready = { ...smtpEnv(587), MEMBER_INVITE_EMAIL_ENABLED: "true" };
    expect(isEmailOtpProviderReady(ready, true)).toBe(true);
    expect(isInviteEmailConfigured(ready)).toBe(true);
    const broken: Partial<typeof ready>[] = [
      { MAIL_SMTP_HOST: "" },
      { MAIL_SMTP_HOST: "  " },
      { EMAIL_OTP_FROM: "" },
      { MAIL_SMTP_PORT: "abc" },
      { MAIL_SMTP_PORT: "70000" },
    ];
    for (const change of broken) {
      // A Resend key does not make a broken SMTP setting ready.
      const env = { ...ready, ...change, RESEND_API_KEY: "re_x" };
      expect(isEmailOtpProviderReady(env, true), JSON.stringify(change)).toBe(false);
      expect(isInviteEmailConfigured(env), JSON.stringify(change)).toBe(false);
    }
    expect(isEmailOtpProviderReady({ ...ready, EMAIL_OTP_ENABLED: "false" }, true)).toBe(false);
    expect(isInviteEmailConfigured({ ...ready, MEMBER_INVITE_EMAIL_ENABLED: "false" })).toBe(false);
  });

  it("uses port 587 when none is set", () => {
    expect(smtpPort({})).toBe(587);
    expect(smtpPort({ MAIL_SMTP_PORT: "465" })).toBe(465);
    expect(smtpPort({ MAIL_SMTP_PORT: "0" })).toBeNull();
  });
});

describe("the TLS rule and the greeting", () => {
  it("requires TLS for the Google relay", () => {
    expect(smtpOptions({ host: "smtp-relay.gmail.com", port: 587 })).toMatchObject({
      secure: false,
      requireTLS: true,
    });
    expect(smtpOptions({ host: "smtp-relay.gmail.com", port: 465 })).toMatchObject({ secure: true });
    expect(smtpOptions({ host: "127.0.0.1", port: 2525 })).toMatchObject({ requireTLS: false });
  });

  it("greets with the sender's domain unless a name is set", () => {
    expect(heloName({ EMAIL_OTP_FROM: FROM })).toBe("aroh.example");
    expect(heloName({ EMAIL_OTP_FROM: "no-reply@dewin.in" })).toBe("dewin.in");
    expect(heloName({ EMAIL_OTP_FROM: FROM, MAIL_SMTP_HELO_NAME: "mail.aroh.example" })).toBe(
      "mail.aroh.example",
    );
  });
});

describe("sending through a local SMTP sink", () => {
  let server: ReturnType<typeof sink>;
  let port: number;

  beforeEach(async () => {
    server = sink();
    port = await server.listen();
  });
  afterEach(async () => {
    await server.close();
  });

  it("delivers the sign-in code", async () => {
    await sendOtpEmail(mailSender(smtpEnv(port)), {
      to: "member@sink.example",
      from: FROM,
      code: "042137",
    });
    expect(server.received).toHaveLength(1);
    const [mail] = server.received;
    expect(mail.helo).toBe("aroh.example");
    expect(mail.from).toBe("no-reply@aroh.example");
    expect(mail.to).toEqual(["member@sink.example"]);
    expect(mail.data).toContain("Subject: Your Metorite sign-in code");
    expect(mail.data).toContain("042137");
  });

  it("delivers the invite", async () => {
    await sendInviteEmail(mailSender(smtpEnv(port)), {
      to: "invitee@sink.example",
      orgName: "Sink Org",
      env: smtpEnv(port),
    });
    expect(server.received.map((m) => m.to)).toEqual([["invitee@sink.example"]]);
    expect(server.received[0].data).toContain("Sink Org");
  });

  it("refuses a recipient that is more than one address, and connects to nothing", async () => {
    const send = mailSender(smtpEnv(port));
    for (const to of [
      "a@sink.example, b@sink.example",
      "a@sink.example\r\nBcc: b@sink.example",
      "Someone <a@sink.example>",
      "",
    ]) {
      await expect(send({ to, from: FROM, subject: "s", text: "t", html: "h" })).rejects.toThrow(
        /not one address/,
      );
    }
    expect(server.connections()).toBe(0);
  });

  it("throws when the server refuses the recipient", async () => {
    const refusing = sink(true);
    const refusingPort = await refusing.listen();
    await expect(
      sendOtpEmail(mailSender(smtpEnv(refusingPort)), {
        to: "member@sink.example",
        from: FROM,
        code: "111111",
      }),
    ).rejects.toThrow();
    expect(refusing.received).toHaveLength(0);
    await refusing.close();
  });

  // 127.0.0.2 is loopback on Linux and Windows, and it is not on the list of
  // hosts that may go without TLS. macOS does not route it.
  it.skipIf(process.platform === "darwin")("sends nothing in clear text to another host", async () => {
    const other = sink();
    const otherPort = await other.listen("127.0.0.2");
    await expect(
      sendOtpEmail(mailSender(smtpEnv(otherPort, "127.0.0.2")), {
        to: "member@sink.example",
        from: FROM,
        code: "222222",
      }),
    ).rejects.toThrow(/STARTTLS|TLS/i);
    expect(other.received).toHaveLength(0);
    await other.close();
  });

  it("sends nothing for an unknown transport", async () => {
    const send = mailSender({ ...smtpEnv(port), MAIL_TRANSPORT: "gmail" });
    await expect(
      send({ to: "member@sink.example", from: FROM, subject: "s", text: "t", html: "h" }),
    ).rejects.toThrow(/No mail transport/);
    expect(server.connections()).toBe(0);
  });

  it("stays on Resend by default, even with an SMTP host set", async () => {
    const fetchSpy = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchSpy);
    try {
      const env = { ...smtpEnv(port), MAIL_TRANSPORT: undefined, RESEND_API_KEY: "re_x" };
      await mailSender(env)({ to: "m@sink.example", from: FROM, subject: "s", text: "t", html: "h" });
    } finally {
      vi.unstubAllGlobals();
    }
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(server.connections()).toBe(0);
  });
});

describe("one seam", () => {
  const root = path.resolve(__dirname, "..", "..");
  const read = (file: string) => readFileSync(path.join(root, file), "utf-8");

  it("sends the code and the invite through mailSender", () => {
    for (const file of ["src/auth.ts", "src/app/api/admin/members/invite/route.ts"]) {
      expect(read(file), file).toContain("mailSender(");
      expect(read(file), file).not.toContain("resendSender(");
    }
  });

  it("lets no other module import the SMTP library", () => {
    const files = execFileSync("git", ["ls-files", "-z", "--", "src"], { cwd: root })
      .toString("utf-8")
      .split("\0")
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));
    expect(files.length).toBeGreaterThan(200);
    const importers = files.filter((f) => /from "nodemailer|require\("nodemailer/.test(read(f)));
    expect(importers.filter((f) => f !== "src/lib/mailTransport.ts")).toEqual([]);
  });
});
