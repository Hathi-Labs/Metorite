<!-- ste-tier: strict -->

# Requests to record again on a real TallyPrime

This box has no TallyPrime, so it cannot prove a new request shape. This list
holds each new or changed request, with the reason and the check. Run them
all in one session on the Tally PC, then bring the answers back, scrubbed as
on 2026-12-02.

**How to run them.** The request files are in `fixtures/requests/`. Replace
`COMPANY NAME`, `LEDGER NAME` and the zero GUID as the table says. The dates
in the files are those of 2026-12-02: the books from 2026-04-01, as of
2026-11-30, and the month of November 2026. Send each
file to `http://127.0.0.1:9000` with POST, and keep the answer and the headers
(the header `RESPSTATUS` matters). TLR-9 adds a PowerShell recorder that does
these steps.

**The scrub.** Keep each date text as it is. The scrub of 2026-12-02 replaced
the text of `BILLDATE` and `BILLDUE` in R07 and R08 with a pseudonym. So the
real date form of the bills report is still not proven.

## The list

| File | Repair | Why | What to check in the answer |
|---|---|---|---|
| `R09b_vouchers_in_range.xml` | TLR-2 (task 4911) | R09, the Day Book report, ignored the month and answered 19 vouchers of one day, each a whole object of about 54 KB. This is a voucher collection whose period is SVFROMDATE and SVTODATE, with a fetch of named fields and the two sub-fields `AllLedgerEntries.LedgerName` and `AllLedgerEntries.Amount` | Vouchers from more than one day of November, all inside 1 to 30 November. Each `VOUCHER` holds a few hundred bytes, with `ALLLEDGERENTRIES.LIST` rows of a ledger name and an amount. If the sub-fields come back empty, say so: the fallback is the whole `AllLedgerEntries` |
| `R13b_vouchers_since.xml` | TLR-4 (task 4913) | R13 came back empty, with TDL Date variables in its filter. This sets the period with SVFROMDATE and SVTODATE, and its filter is `$AlterID > 0` only | Every voucher of November, each with an `ALTERID`. Then change the 0 to the `ALTERID` of a voucher in the middle of the answer, and expect only the vouchers above it |
| `R11b_voucher_by_guid.xml` | TLR-3 (task 4912) | R11, the object export by GUID, answered "Could not find Voucher" (RESPSTATUS 0). This is a collection with a filter on `$Guid`, the shape of R12, which worked | Use the GUID of the first voucher of R09 (the one that R11 failed on). Expect exactly one `VOUCHER` with that `GUID`. Then run it again with the GUID of a voucher from April, to prove that an old voucher is found too |
| `R03b_ledgers_to_date.xml` | TLR-6 (task 4915) | R03 sent no period, and 3,390 of 4,012 ledgers had an empty `CLOSINGBALANCE`. This sends SVFROMDATE and SVTODATE | Count the ledgers with an empty `CLOSINGBALANCE`. Expect far fewer than 3,390: only ledgers with a balance of zero. Note the size and the time of the answer |
| `R06c_ledger_vouchers_collection.xml` | TLR-5 (task 4914) | R06, the Ledger Vouchers report, answered `<ENVELOPE></ENVELOPE>`. That answer is the same for an empty month and for a name that Tally did not match. This is a collection of type `Vouchers : Ledger`, child of the ledger, with the name as a variable value | Use the busiest ledger of November, for example the bank ledger. Expect its vouchers of November only, each with an `ALLLEDGERENTRIES.LIST` row for that ledger. If R06c is empty and R09b has vouchers of that ledger, `CHILDOF` failed. Then the fix is R09b, and the bridge keeps the vouchers of that ledger |
| `R06d_one_ledger.xml` | TLR-5 (task 4914) | The statement needs Tally's balance. This is one ledger, filtered by its exact name, with the period of the month | Use the same ledger as R06c. Expect one `LEDGER` with a `CLOSINGBALANCE` equal to the balance on 30 November in the Tally screen |
| `R06_ledger_vouchers.xml` | TLR-5 (task 4914) | Run the old report again, with the same ledger as R06c. It tells whether the first R06 had a wrong name or an empty month | If this answer has rows, the first R06 was an empty month. If it is empty again, the report needs a request that the bridge does not send now |
