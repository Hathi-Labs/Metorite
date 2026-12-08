# Recorded answers of Business Central (BC-OP-5)

<!-- ste-tier: strict -->

This folder holds the scrubbed answers of a real Business Central. The
recorder `recorder/record_bc.py` writes them. Spec:
`integrations_console.md` §3.8.15.8.

**There is no recording yet.** No Windows host is free for BcContainerHelper,
so CI never talks to a real BC. A person must run the steps below.

## What you need

- A Business Central test server: a BC container on Windows, or the test
  server of the customer. Do not record on a production company.
- A machine that reaches it, with Git and `uv`.
- A BC user that only reads, and its web-service access key. For `windows`,
  a domain user and its password.
- The two web services: publish page 25 as `CustomerLedgerEntries` and page
  29 as `VendorLedgerEntries`.
- On a BC container, add test companies with these names. They show what a
  `nextLink` does with odd characters: `Müller (DE)`,
  `Sales / Service GmbH` and `Q4 %FF Sales`.
- In each company, one customer with 3 or more ledger entries in the date
  range. Use the same customer number in each company.

## Run it

Open a terminal in `apps/connectors/tally_bridge`. The recorder asks for the
key. Do not put the key in the command.

```powershell
uv run python recorder/record_bc.py `
  --url https://bc01.office.lan:7048 --instance BC230 --user BCREADER `
  --company "CRONUS International Ltd." --company "Müller (DE)" `
  --company "Sales / Service GmbH" --company "Q4 %FF Sales" `
  --from 2026-04-01 --to 2026-06-30 `
  --customer 10000 --vendor 10000 --account 2910
```

- The first `--company` gets every tool. Each other one gets the ledger read.
- For a self-signed certificate, add `--tls pin --cert-sha256 <fingerprint>`.
- Run it again with `--auth windows --user DOMAIN\user`.
- Run it again on a server with `ApiServicesEnabled` off, with
  `--label api-off`.
- If your server sets `PublicODataBaseUrl`, record with that setting on. The
  recorder shows if a `nextLink` names another host.

## The balance question

At the end, the console shows the balances with `le` and with `eq`. Open the
Chart of Accounts in BC, and filter it to the date of `--to`. Type the
operator that shows the same balance. These console lines hold real values.
Do not copy them into a task, a chat or a mail.

## Before you commit

1. Open each file and read it. The names must be tokens, such as
   `SCRUBBED-displayName-1`.
2. Run the checks from the root of the repository:

```bash
uv run pytest tests/unit/test_bc_fixtures.py tests/unit/test_bc_recorded.py
```

3. Commit only the `RECORDED_SCRUBBED_*.json` files, on a branch.

The suite also fails on a recording with no rows. Then record again with
inputs that give rows.

A failed case in `test_bc_recorded.py` for another reason shows a bug of the reader or of a
tool. Keep the files, and put the failure on task 5608.

## What the scrub keeps

- It keeps dates, booleans, the enums of BC, currency codes and the version.
- It replaces each other text with a token, and each GUID with a synthetic one.
- It replaces each number. An amount as text keeps its separators and its
  number of digits, so it still shows the size of the amount.
- It keeps the punctuation and the encoding of a company name, and not its
  letters.
- It drops each company that you did not name.
- It keeps no `$metadata` XML. It keeps the names of the API v2.0 entity sets,
  and the known fields of the two ledger services.

## What the facts file answers

`RECORDED_SCRUBBED_<label>_facts.json` holds these facts of §3.8.15.8:

| Question | Field |
|---|---|
| The case of the instance in a `nextLink` | `next_links[].instance` |
| A raw non-ASCII character or space in a `nextLink` | `raw_non_ascii`, `raw_space` |
| A raw `/` in a company segment | `raw_slash` |
| A `%` with hex digits that are not UTF-8 | `escapes_not_utf8` |
| `PublicODataBaseUrl` in a `nextLink` | `host_same`, `port_same`, `scheme_same` |
| The operator of `trialBalances.dateFilter` | `balance_operator_matches` |
| The entity with `currencyCode` of the company | `companyInformation`, `metadata.api_sets_with_currencyCode` |
| What `systemVersion` holds | `systemVersion` |
| The entity set names, and pages 25 and 29 | `metadata` |
