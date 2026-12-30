# Business Central fixtures (BC-OP-2)

Each file here is SYNTHETIC. A person wrote it by hand, and no real Business
Central sent it. A SYNTHETIC match never counts as a pass of a recorded case
(`apps/connectors/AGENTS.md` rule 5).

The fake server `tests/unit/bc_fake_server.py` serves these files. The
recorder of BC-OP-5 writes the recorded files to `recorded/`.

- `SYNTHETIC_api_companies.json`: the API v2.0 `companies` list.
- `SYNTHETIC_api_customers.json`: the API v2.0 `customers` of the first
  company. It holds `O'Brien & Co` and four rows that a bad filter can match.
- `SYNTHETIC_odata_companies.json`: the OData V4 `Company` list.
- `SYNTHETIC_odata_CustomerLedgerEntries.json`: the OData V4 page 25 rows,
  with 3 rows for each company. The company names test the paging rule of
  the reader. A `nextLink` must point to the resource of page 1, so each name
  must page in its raw form and in its encoded form:
  - `SYNTHETIC Kay's Stores & Co` has a `'` and an `&`.
  - `Müller (DE)` has a character outside ASCII and brackets.
  - `Sales / Service GmbH` has a `/` in the name.
  - `A; B Ltd` has a `;`.
  - `100% Foods` has a `%` that does not start two hex digits.

BC-OP-3 adds the rows of the read tools. Each `SYNTHETIC_api_<entity>.json`
holds the rows of the first company (`company_id`):

- `vendors`, `items` and `generalLedgerEntries`.
- `salesOrders`, `salesInvoices` and `salesCreditMemos`. An invoice has
  `dueDate` and `remainingAmount`.
- `purchaseOrders`, `purchaseInvoices` and `purchaseCreditMemos`.
- `salesOrderLines` and the five other line files: the lines of the first
  document of each type. They are out of order on purpose.
- `companyInformation`: the local currency code of the company (`INR`).
- `trialBalances`: one list of rows for each date in `by_date`. The amounts
  are text, such as `72,893.84`, as in the example of Microsoft. The fake
  serves the newest list on or before the date of `dateFilter`.

`SYNTHETIC_odata_VendorLedgerEntries.json` holds the OData V4 page 29 rows
of `SYNTHETIC Kay's Stores & Co`. The fake serves it only when a test adds
`VendorLedgerEntries` to `services`.
