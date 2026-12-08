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
  for each company. One company name has a `'` and an `&`. One name has a
  space, brackets and a character outside ASCII.
