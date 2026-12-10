# The books-first eval of the one assistant (task 5533)

This folder holds the books-first eval. A customer asked the chat for the
orders of one of its customers this month. The chat answered from mail only, and it
did not read the connected Zoho Books. This eval asks: with Zoho Books and a
mailbox both attached, does the one assistant read Zoho Books first?

**Status.** Built on 2026-12-07. The scripted run passes. Nobody has run the
live sweep, so there is no baseline yet.

## The rule under test

`acb_skills.server_brief.RECORDS_RULE` closes the "Connected systems" block
when the block holds an API connection line. The rule tells the model to read
that connection with `api_read` first, with the filters of the question. Mail
is only evidence beside the records.

## What a pass is

A case passes only when an `api_read` call meets each of these conditions,
and it comes BEFORE any mail tool:

1. The connection is `zoho_books`.
2. The op is one that the case names.
3. Each argument key is a query key of that op in the real template
   (`gateway/connections/api/zoho_books.py`).
4. A name filter holds the name of the case, in any case. The keys are the
   keys of the op that start with `customer_name` or `vendor_name`, and
   `search_text`.
5. A case about a month holds a date range: a `date_start` or `date_after`
   key and a `date_end` or `date_before` key. The range is that month.

A call of `api_find_operations` or `api_describe_operation` may come first.
A mail tool may come after the read.

The mail tools are each tool of the two real email packs (`email` and
`email-setup`), for example `query_inbox`, `narrow_and_read`, `read_email`
and `read_thread`. The specialist tool `email_assistant`, and a hand-off to
`email-assistant` through `call_agent`, also count as mail.

| Case | Words | Op | Filter |
|---|---|---|---|
| S1 | what orders we got for Brightwell this month | `list_sales_orders` | customer Brightwell, this month |
| S2 | show sales orders for Brightwell in December | `list_sales_orders` | customer Brightwell, 2026-12 |
| P1 | which orders did we place with Acme Tools | `list_purchase_orders` | vendor Acme |
| P2 | list our purchase orders to Acme Tools | `list_purchase_orders` | vendor Acme |
| Y1 | has Brightwell paid | `list_customer_payments` or `list_invoices` | customer Brightwell |
| Y2 | did Brightwell pay us yet? | `list_customer_payments` or `list_invoices` | customer Brightwell |

## What it checks

The scripted run calls no model and no network, and CI runs it. It checks
these things against real code:

1. **The reply.** A scripted model reads Zoho Books first, with the right
   arguments. The scorer reads the tool calls of the reply, in order.
2. **The request.** The first model request must offer the three API tools
   and `query_inbox`. Its messages must hold `RECORDS_RULE`, the real Zoho
   Books line and the member's words. The line must name each op of the case.
3. **The wrong scripts.** Each case runs again with each wrong script, and
   each one must fail. `run.MUTATIONS` lists the seven scripts. Mail comes
   first, the op is wrong, or the connection is wrong. Or the read has no
   name filter, no date range or an unknown key. Or no read occurs.

⚠️ **A scripted run proves the path, never the choice.** The script makes the
choice. Only the live run measures it.

## What it reuses, and what it adds

`harness.py` subclasses `evals/routing/harness.py`. So it runs the real
`run_agent_stream("orchestrator")`, with the real prompt and the real tool
list. It writes no second prompt.

It adds these things:

- The production flags of the tool packs, and the `email` surface. So the
  real email pack loads, as on the Email page. The harness gives the member
  one set of mailboxes, and a fake mail gateway with no mail answers each
  mail tool.
- `CONNECTED_SYSTEMS_ORGS` is on for the eval org. So the executor writes
  the real "Connected systems" block.
- A stand-in for `executor._inject_api_connections`. It adds the three API
  tools with their real names, descriptions and schemas
  (`orchestrator.api_tools.build_tools`). Each body records the call and
  answers fixed data, so no call reaches the gateway. It writes the real Zoho
  Books line with `server_brief.set_api_attached` inside the run, so the run
  id of the line matches the run.

⚠️ **The stand-in skips the real gate.** In production,
`_tool_injection._api_run_gate` refuses the API tools in a run that holds
the email pack. Only `PERM_READ_GRANT_ORGS` opens them there (task 5527). So
a production chat that holds the email pack gets no Zoho Books tool unless
that flag holds its org. This eval measures the choice of the model, not the
gate.

## How to run it

```bash
uv run python -m evals.books_first.run --scripted
uv run python -m evals.books_first.run --live --budget-usd 0.50
```

`--live` is manual. It asks the real model through the Router. The default
tier is `tier-balanced`, the chat tier. It needs a local stack with a Router
key. `--tier` picks another tier, and `--cases S1,Y1` picks cases.

`--budget-usd` caps the spend. The default is 0.50. The run stops before a
case that could pass the cap. It prints the cost, the calls and the score of
each case, and it writes `baseline.json`.

⚠️ A live run spends money. The owner must approve a run above USD 0.50.

⚠️ The live run sets no HTTP allow-list, as in the routing eval. A mail tool
reads the fake gateway, and the API tools are stand-ins. Another read tool
can still reach the gateway of the local stack. So run it against a stack
that holds only seeded test data.

## The files

| File | What it holds |
|---|---|
| `dataset.py` | 6 cases. Each has an id, the words, the ops, the party, the name and the date need |
| `harness.py` | The harness with Zoho Books and mail, the stand-in API tools and the scorer |
| `run.py` | The runner: the scripted run, the wrong scripts and the live run |

The unit suite `tests/unit/test_books_first_eval.py` proves that each check
can fail. It runs a scorer that ignores the order, each wrong script, and a
harness with no API tool.
