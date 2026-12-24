/**
 * `failureWords`: a failure becomes words a member reads (`DESIGN_SYSTEM.md`
 * §10 and §12 beat 4, CRM-U17b-1). Never a status code, never "Gateway
 * error", never "[object", never a stack.
 */
import { describe, expect, it } from "vitest";

import { CONNECTION_DROPPED, FAILURE_FALLBACK, REQUEST_STOPPED, failureWords } from "./failureWords";

const RAW_SHAPES: [string, unknown][] = [
  ["the CRM fallback with a status", new Error("Gateway error 502")],
  ["a bare HTTP status", new Error("HTTP 500")],
  ["a status line", new Error("500 Internal Server Error")],
  ["a status text", new Error("Bad Gateway")],
  ["a status in a sentence", new Error("Request failed with status code 404")],
  ["String(err) of an object", "[object Object]"],
  ["a plain object", { detail: "x" }],
  ["a JSON body", new Error('{"detail":"stage_locked"}')],
  ["an HTML page", new Error("<!DOCTYPE html><html>")],
  ["a stack", new Error("TypeError: x is undefined\n    at save (store.ts:12:3)")],
  ["an error name in front of the message", new Error("TypeError: Cannot read properties of undefined")],
  ["an empty message", new Error("   ")],
  ["undefined", undefined],
  ["null", null],
  ["a number", 500],
  ["the word undefined", "undefined"],
  ["a dump", new Error("x".repeat(400))],
];

describe("failureWords never shows a raw failure", () => {
  it.each(RAW_SHAPES)("%s gives the fallback", (_name, error) => {
    const words = failureWords(error);
    expect(words).toBe(FAILURE_FALLBACK);
    expect(words).not.toMatch(/gateway error|\[object|\b[1-5]\d\d\b|\n\s*at\s/i);
  });

  it("FAILURE_FALLBACK says what to do (§10)", () => {
    expect(FAILURE_FALLBACK).toMatch(/Try again\.$/);
  });
});

describe("failureWords keeps a clean reason", () => {
  it("an Error with a sentence gives the sentence", () => {
    expect(failureWords(new Error("A stage with this name exists."))).toBe("A stage with this name exists.");
  });

  it("an object with a message gives it, so a CrmError works too", () => {
    expect(failureWords({ message: "  You cannot edit this stage.  " })).toBe("You cannot edit this stage.");
  });

  it("a plain string gives itself", () => {
    expect(failureWords("The rule has no field.")).toBe("The rule has no field.");
  });

  it("a number that is not a status stays", () => {
    expect(failureWords(new Error("A name has at most 120 letters."))).toBe("A name has at most 120 letters.");
  });
});

describe("a lost connection", () => {
  it.each(["Failed to fetch", "NetworkError when attempting to fetch resource.", "Load failed"])(
    "%s says the connection dropped",
    (message) => {
      expect(failureWords(new TypeError(message))).toBe(CONNECTION_DROPPED);
    },
  );
});

describe("the fallback", () => {
  it("the caller's words replace the default", () => {
    const mine = "Could not save the stage. Try again.";
    expect(failureWords(new Error("HTTP 503"), mine)).toBe(mine);
    expect(failureWords(undefined, mine)).toBe(mine);
  });

  it("a clean reason wins over the caller's words", () => {
    expect(failureWords(new Error("The name is taken."), "Could not save.")).toBe("The name is taken.");
  });
});

/** Let the engine throw, and give back what the catch receives. */
function caught(fn: () => unknown): unknown {
  try {
    fn();
  } catch (err) {
    return err;
  }
  throw new Error("the engine threw nothing");
}

describe("a real engine error never shows its message", () => {
  const REAL: [string, () => unknown][] = [
    ["JSON.parse of an HTML answer (SyntaxError)", () => JSON.parse("<!DOCTYPE html><html>")],
    ["JSON.parse of a cut answer (SyntaxError)", () => JSON.parse('{"a":')],
    ["a property of null (TypeError)", () => (null as unknown as { id: string }).id],
    ["a call of a value that is no function (TypeError)", () => (undefined as unknown as () => void)()],
    ["a name that is not defined (ReferenceError)", () => (0, eval)("undefinedFn()")],
    ["a negative array length (RangeError)", () => new Array(-1)],
    ["a bad URI escape (URIError)", () => decodeURIComponent("%")],
  ];

  it.each(REAL)("%s gives the fallback", (_name, fn) => {
    const err = caught(fn);
    expect(err).toBeInstanceOf(Error);
    expect(failureWords(err)).toBe(FAILURE_FALLBACK);
    expect(failureWords(err, "Could not save. Try again.")).toBe("Could not save. Try again.");
  });

  it("the message of an engine error alone is caught too, when the name is lost", () => {
    for (const fn of REAL.map(([, f]) => f)) {
      const message = (caught(fn) as Error).message;
      expect(failureWords(message)).toBe(FAILURE_FALLBACK);
    }
  });

  it("Node's fetch failed is a lost connection, not an engine error", () => {
    expect(failureWords(new TypeError("fetch failed"))).toBe(CONNECTION_DROPPED);
  });
});

describe("a request that stopped", () => {
  it("an AbortError gives REQUEST_STOPPED", () => {
    const controller = new AbortController();
    controller.abort();
    expect(failureWords(controller.signal.reason)).toBe(REQUEST_STOPPED);
    expect(failureWords(new DOMException("This operation was aborted", "AbortError"))).toBe(REQUEST_STOPPED);
    expect(failureWords(new DOMException("Signal timed out.", "TimeoutError"))).toBe(REQUEST_STOPPED);
  });

  it("the message alone gives REQUEST_STOPPED", () => {
    expect(failureWords(new Error("This operation was aborted"))).toBe(REQUEST_STOPPED);
  });
});

describe("a status code inside a sentence", () => {
  it.each(["You got a 401 from the server.", "Not found (404).", "The server answered 503.", "404: Not Found", "502 Bad Gateway", "404"])(
    "%s gives the fallback",
    (message) => {
      expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
    },
  );

  it.each(["Over 500 records cannot move at once.", "500 records is the limit.", "The import returned 200 rows with no owner."])(
    "a count stays: %s",
    (message) => {
      expect(failureWords(new Error(message))).toBe(message);
    },
  );
});

describe("database, path, token and address text", () => {
  it.each([
    'duplicate key value violates unique constraint "crm_stages_pkey"',
    'insert or update on table "crm_deals" violates foreign key constraint "crm_deals_stage_fkey"',
    'relation "crm_stage" does not exist',
    "SQLSTATE 23505",
    "Could not open src/app/crm/lib/api.ts",
    "Cannot find module node_modules/react/index.js",
    "C:\\Users\\dev\\app\\store.ts",
    "Open https://example.com/hook?token=abc123 to finish.",
    // A JWT-shaped string, built at run time so the file holds no literal that
    // a secret scan reads as a token.
    ["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0NTY3ODkwIn0", "c2lnbmF0dXJlc2ln"].join("."),
    "owner@example.com",
  ])("%s gives the fallback", (message) => {
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
  });

  it("a sentence that names an address stays", () => {
    const message = "owner@example.com already has a seat.";
    expect(failureWords(new Error(message))).toBe(message);
  });
});

describe("the length counts characters", () => {
  it("299 CJK characters stay, 301 give the fallback", () => {
    expect(failureWords(new Error("名".repeat(299)))).toBe("名".repeat(299));
    expect(failureWords(new Error("名".repeat(301)))).toBe(FAILURE_FALLBACK);
  });

  it("an emoji counts once", () => {
    const message = "😀".repeat(200);
    expect(failureWords(new Error(message))).toBe(message);
  });
});

describe("an error that the platform made gives the fallback by its shape", () => {
  // Each message here matches no raw text rule. Only the platform rule
  // (`isPlatformError`) stops it, so removing that rule turns these red.
  const ENGINE: [string, () => unknown][] = [
    ["new URL of a bad address (TypeError)", () => new URL("x")],
    ["BigInt of a word (SyntaxError)", () => BigInt("x")],
    ["a bad language tag (RangeError)", () => new Intl.NumberFormat("zz-invalid-")],
    ["a negative repeat (RangeError)", () => "abc".repeat(-1)],
    ["a Symbol made into text (TypeError)", () => (Symbol() as unknown as string) + ""],
  ];

  it.each(ENGINE)("%s", (_name, fn) => {
    const err = caught(fn) as Error;
    expect(err).toBeInstanceOf(Error);
    expect(failureWords(err.message)).toBe(err.message.trim());
    expect(failureWords(err)).toBe(FAILURE_FALLBACK);
  });

  const DOM: [string, string][] = [
    ["Failed to execute 'setItem' on 'Storage': Setting the value of 'x' exceeded the quota.", "QuotaExceededError"],
    ["The request is not allowed by the user agent or the platform in the current context.", "NotAllowedError"],
    ['Blocked a frame with origin "http://a" from accessing a cross-origin frame.', "SecurityError"],
    ["() => 1 could not be cloned.", "DataCloneError"],
  ];

  it.each(DOM)("a DOMException: %s (%s)", (message, name) => {
    expect(failureWords(message)).toBe(message);
    expect(failureWords(new DOMException(message, name))).toBe(FAILURE_FALLBACK);
  });

  it("structuredClone of a function throws a DataCloneError, and it gives the fallback", () => {
    const err = caught(() => structuredClone(() => 1));
    expect(failureWords(err)).toBe(FAILURE_FALLBACK);
  });

  it("an app error class keeps its clean words", () => {
    class CrmError extends Error {
      status = 409;
      constructor(message: string) {
        super(message);
        this.name = "CrmError";
      }
    }
    class ZodError extends Error {
      constructor(message: string) {
        super(message);
        this.name = "ZodError";
      }
    }
    expect(failureWords(new CrmError("A stage with this name exists."))).toBe("A stage with this name exists.");
    expect(failureWords(new ZodError("The name is too long."))).toBe("The name is too long.");
    // A ZodError's usual message is a JSON list, and the body rule stops it.
    expect(failureWords(new ZodError('[{"code":"too_big"}]'))).toBe(FAILURE_FALLBACK);
  });
});

describe("the names of a stopped request and a lost connection, on their own", () => {
  it("an AbortError with a clean message gives REQUEST_STOPPED by its name", () => {
    expect(failureWords(new DOMException("The user left.", "AbortError"))).toBe(REQUEST_STOPPED);
    expect(failureWords(new DOMException("It took too long.", "TimeoutError"))).toBe(REQUEST_STOPPED);
  });

  it("a NetworkError with a clean message gives CONNECTION_DROPPED by its name", () => {
    expect(failureWords(new DOMException("The line went down.", "NetworkError"))).toBe(CONNECTION_DROPPED);
  });
});

describe("more raw shapes", () => {
  it.each([
    "HTTP/1.1 502",
    "The server sent a 5xx.",
    "Failed to load resource: the server responded with a status of 500",
    "We got 401 Unauthorized.",
    "404 Not Found",
    "Unexpected end of form",
    "SELECT id FROM crm_stages WHERE org = 1",
    "SELECT * FROM crm_stages;",
  ])("%s gives the fallback", (message) => {
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
  });
});

describe("clean sentences that look a little like raw text stay", () => {
  it.each([
    "Select a stage from the list.",
    "Move the deal from SELECT stage to the next.",
    "400 Deals is the cap.",
    "The name is not defined for this stage.",
    "Your file is not valid JSON, remove the trailing comma.",
    "Probability is not a function of the stage here.",
    "The CSV has an unexpected token in row 4.",
  ])("%s", (message) => {
    expect(failureWords(new Error(message))).toBe(message);
  });
});

describe("Postgres constraint text (round 3)", () => {
  it.each([
    'null value in column "name" of relation "crm_deals" violates not-null constraint',
    'ERROR:  null value in column "name" of relation "crm_deals" violates not-null constraint',
    'duplicate key value violates unique constraint "crm_stages_pkey"',
    'insert or update on table "crm_deals" violates foreign key constraint "crm_deals_stage_fkey"',
    'new row for relation "crm_deals" violates check constraint "crm_deals_amount_check"',
  ])("%s gives the fallback", (message) => {
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
  });

  it.each([
    "ERROR:  INSERT INTO crm_deals (id, name) VALUES ($1, $2)",
    "ERROR:  update crm_deals set stage = $1 where id = $2",
    "ERROR:  select id from crm_deals where org = 1",
    "ERROR:  DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid)",
    'ERROR:  syntax error at or near "FROM"',
    "ERROR:  permission denied for table crm_deals",
    'ERROR: INSERT INTO crm_deals (id) VALUES ($1)',
    "connect ECONNREFUSED 127.0.0.1:5432",
    "getaddrinfo ENOTFOUND db",
    'Traceback (most recent call last):\n  File "x.py", line 1',
  ])("raw database, Node or Python text %s gives the fallback", (message) => {
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
    expect(failureWords(message)).toBe(FAILURE_FALLBACK);
  });

  it("a bare Error: prefix stays, because it can start a sentence", () => {
    expect(failureWords(new Error("Error: the stage name is empty."))).toBe("Error: the stage name is empty.");
  });
});

describe("a SQL statement, by its structure and in any case", () => {
  const STATEMENTS = [
    "SELECT id FROM crm_deals WHERE org = 1",
    "DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid)",
    "INSERT INTO crm_deals (id, name) VALUES ($1, $2)",
    "UPDATE crm_deals SET stage = $1 WHERE id = $2",
  ];
  it.each([...STATEMENTS, ...STATEMENTS.map((s) => s.toLowerCase())])("%s gives the fallback", (message) => {
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
  });

  it.each([
    "Select a stage from the list.",
    "Move the deal from SELECT stage to the next.",
    "Update the stage name, then save.",
    "Delete from the board only the lost deals.",
    "With a plan, the deal moves faster.",
    "Select a stage, then press Save?",
  ])("a sentence stays: %s", (message) => {
    expect(failureWords(new Error(message))).toBe(message);
  });
});

describe("more engine, network and Node text when the name is lost", () => {
  it.each([
    "Assignment to constant variable.",
    "Converting circular structure to JSON",
    "Cannot convert undefined or null to object",
    "Invalid or unexpected token",
    "ECONNREFUSED 127.0.0.1:8000",
    "ENOENT: no such file or directory, open '/nonexistent/zz'",
    "ETIMEDOUT",
  ])("%s gives the fallback", (message) => {
    expect(failureWords(message)).toBe(FAILURE_FALLBACK);
    expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
  });

  it("Network request failed is a lost connection", () => {
    expect(failureWords(new Error("Network request failed"))).toBe(CONNECTION_DROPPED);
  });

  it("a word that only starts with E stays", () => {
    expect(failureWords(new Error("EMAIL is a field you must fill."))).toBe("EMAIL is a field you must fill.");
  });
});

describe("the status phrase is case-sensitive", () => {
  it.each(["The 401 unauthorized rows were hidden.", "We moved 404 not found items."])("a sentence stays: %s", (message) => {
    expect(failureWords(new Error(message))).toBe(message);
  });

  it.each(["401 Unauthorized", "The answer was 404 Not Found.", "502 Bad Gateway", "500 Internal Server Error"])(
    "%s gives the fallback",
    (message) => {
      expect(failureWords(new Error(message))).toBe(FAILURE_FALLBACK);
    },
  );
});

describe("an error of another realm", () => {
  it("an engine error of another realm gives the fallback", async () => {
    const vm = await import("node:vm");
    const err = vm.runInNewContext('new TypeError("Invalid URL")');
    expect(err instanceof Error).toBe(false);
    expect(failureWords(err)).toBe(FAILURE_FALLBACK);
  });

  it("a plain Error of another realm keeps its words", async () => {
    const vm = await import("node:vm");
    const err = vm.runInNewContext('new Error("The stage is locked.")');
    expect(failureWords(err)).toBe("The stage is locked.");
  });

  it("a DOMException-tagged object gives the fallback", () => {
    const foreign = { name: "QuotaExceededError", message: "The quota is full.", [Symbol.toStringTag]: "DOMException" };
    expect(failureWords(foreign)).toBe(FAILURE_FALLBACK);
  });
});

describe("failureWords never throws", () => {
  it("a throwing getter gives the fallback", () => {
    const bad = {
      get message(): string {
        throw new Error("boom");
      },
    };
    expect(failureWords(bad)).toBe(FAILURE_FALLBACK);
  });

  it("a Proxy whose traps throw gives the fallback", () => {
    const trap = new Proxy(
      {},
      {
        get() {
          throw new Error("boom");
        },
        getPrototypeOf() {
          throw new Error("boom");
        },
      },
    );
    expect(failureWords(trap, "Could not save.")).toBe("Could not save.");
  });
});
