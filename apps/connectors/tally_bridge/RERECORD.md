<!-- ste-tier: strict -->

# Requests to record again on a real TallyPrime

This box has no TallyPrime, so it cannot prove a new request shape. This list
holds each new or changed request, with the reason and the check. Run them
all in one session on the Tally PC, then bring the answers back, scrubbed as
on 2026-12-02.

**How to run them.** Run `recorder\record.ps1` on the Tally PC, in Windows
PowerShell. It needs no Python. Give it the company, a busy ledger and the
dates. Give it also the GUID, the type and the number of one voucher from
R09b. The README shows the command.

**What it keeps.** It sends each file of `fixtures/requests/`. It keeps each
answer, its headers and a run log. The header `RESPSTATUS` matters.

**The scrub.** Keep each date text as it is. The scrub of 2026-12-02 replaced
the text of `BILLDATE` and `BILLDUE` in R07 and R08 with a pseudonym. So the
real date form of the bills report is still not proven.

## What run 5 proved (2026-12-04)

- **R11b and R12** answer one real voucher when they get a real GUID or a real
  number. They leave this list.
- **R04, R05, R07, R08 and R10** answer in less than 250 ms.
- **R09b with only SVFROMDATE and SVTODATE answers the whole year.** The month
  of November gave 2937 vouchers, and the month of April gave 2936.
- **R13b with a `$AlterID` FILTER works.** Tally honours a FILTER formula
  inside the collection.
- **R03b hangs TallyPrime.** It ran for 300 s, and then port 9000 did not
  answer until a restart. The bridge does not send it again (TLR-11, task
  5115). The fence is `tests/unit/test_tally_bridge_run5.py`.
- After a restart, the licence dialog can block port 9000. Pick "Use License
  From Network".

## The list

The recorder now waits for R01 before each request. If TallyPrime stops
answering for 300 s, the recorder stops and names the request that it sent
last.

| File | Repair | Why | What to check in the answer |
|---|---|---|---|
| `R09b_vouchers_in_range.xml` | TLR-11 (task 5115) | The month is now a FILTER formula on `$Date` inside the collection, such as `$Date >= $$Date:"01-Nov-2026"`. The static variables alone gave the whole year | Every voucher has a date inside the month. The count is near one month of vouchers, not 2937. Note the size and the time |
| `R14_voucher_types.xml` | CONN-7e (task 5693) | `list_vouchers` with a type now reads the voucher type masters. On 8 Dec, type Sales gave 0 rows | Each child type of Sales names its parent in `PARENT`. Also run `list_vouchers` for the same month with no type: 0 rows there means the `$Date` FILTER of R09b drops every voucher |
| `R13b_vouchers_since.xml` | TLR-11 (task 5115) | The same date formula, and `$AlterID > 0` | Every voucher has a date inside the month and an `ALTERID` |
| `R03c_ledger_names.xml` | TLR-11 (task 5115) | The ledger list with the name and the group only. It asks for no balance, so Tally works out no balance | Every ledger of the company, with a `PARENT`. Note the size and the time. It must answer in a few seconds |
| `R03c_ledger_names.xml` | TLY-4b (task 5571) | The ledger names request now also fetches `OpeningBalance`, a stored field. It still asks for no `ClosingBalance` and no period | Every ledger has a `PARENT` and an `OPENINGBALANCE` that is filled. It must answer in a few seconds. The local copy works the closing out from it |
| `R13b_vouchers_since.xml` | TLY-4b (task 5571) | The voucher fetch adds `AllInventoryEntries.AccountingAllocations`, `IsCancelled` and `IsOptional`. Use an item-invoice sales voucher, a cancelled voucher and an optional voucher | The item invoice shows `ACCOUNTINGALLOCATIONS.LIST` with the sales ledger, and its rows sum to zero. The cancelled and optional vouchers show `ISCANCELLED` or `ISOPTIONAL` as `Yes`. If the allocations are absent, the copy gives no balance for the company, and the TDL needs a repair |
| `R06c_ledger_vouchers_collection.xml` | TLR-5, TLR-11 | A collection of type `Vouchers : Ledger`, child of the ledger, now with the same date formula | Use the busiest ledger of the month. Expect its vouchers of the month only. If the answer is empty and R09b has vouchers of that ledger, `CHILDOF` failed |
| `R06d_one_ledger.xml` | TLR-5 (task 4914) | One ledger by its exact name, with the period of the month. `find_ledgers` now asks each balance this way | Use the same ledger as R06c. Expect one `LEDGER` with a `CLOSINGBALANCE` equal to the balance on the last day of the month in the Tally screen |
| `R06_ledger_vouchers.xml` | TLR-5 (task 4914) | The old report, with the same ledger as R06c. It tells a wrong name from an empty month | If this answer has rows, the first R06 was an empty month |
