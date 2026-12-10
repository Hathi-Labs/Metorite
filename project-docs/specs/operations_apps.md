# The Operations apps: inventory, procurement, BOM, production and operational accounting as standard apps (WS-OPS)

> **Product:** Metorite · **Feature:** the Operations apps (D207.5 to D207.8) · **Updated:** 2026-11-30 · **Owner:** vjvarada

> **Status:** 🆕 **ACTIVE, 2026-12-01 (OPM-0, task 2824, merged in PR 3206).** OPM-1a, OPM-1b, OPM-1, OPM-1c and OPM-1d are merged on main (PRs 3228, 3269, 3289, 3305 and 3308). All are dark. OPM-1f, OPM-1e-3 and OPM-1e-4 (tasks 4736, 5173 and 5174) are built on branches, and §13 holds the state of each slice. The Studio stack under it is built in part and dark (§3).

> **Verified against code on 2026-11-30** at `origin/main` `a083cd9f8`, for each path of §15.

> **Board:** epic WS-OPS, task 2819, in the AI Studio project. §13 holds the slices and the rungs. The AI Studio project names this epic as its Rung 10. This spec uses its own rung names, "OPS Rung N", so that the two ladders do not clash.

> **Decisions:** D207 is the base (OPS-Q1 to OPS-Q3, standard apps, one capability set). D12, D15, D52 to D54, D131.7, D136, D145, D205, D211, D218 and D238 bind it. §17 holds one new owner question, OPS-Q4.

> **Gate summary:** each build slice is AGENT-SAFE and ships dark, except the rows that §13 marks OWNER-GATE. A slice that changes the Studio store is a shared seam, so its merge waits for the owner's approval (`contributor_playbook.md` §6).

---

## 0. The answer in one screen

1. **The modules are a standard app.** OPS Rungs 1 to 3 ship as ONE package, `operations`, in the one template registry. Each module is a group of its pages. An org turns it on from Apps (D207.7). It has no private table, route or hook (D207.8). §3.4 says why it is one package.
2. **One item, one party.** An item is the catalog product with a stock facet (OPS-Q2). A party is the CRM company, with GST fields as extension fields. No second item store or party store exists.
3. **Stock comes from a ledger.** The stock ledger is an append-only Studio object. Only the posting module writes it and the balance cache beside it. No person edits an on-hand number.
4. **Work is a task.** A work order and a maintenance job are tasks in the one task store. They show in Projects, My Day and Calendar.
5. **AI proposes, a person confirms.** The MRP run and every other logic module return proposed writes. A person approves them on one card.
6. **Accounting stays operational.** Metorite keeps receivables, payables, cost, margin and stock value. It exports vouchers to Tally Prime, then Zoho Books. It files nothing with the government (OPS-Q1).

**The first demo** (OPS Rung 1). Fracktal's items show their stock at each location. A member records a goods receipt, and the stock and its moving-average value change through the ledger.

---

## 1. Scope and non-goals

### 1.1 In scope

- Seventeen module rows, OPM-1 to OPM-17 (§4). OPM-15 is dropped, and its id stays reserved (R2).
- The data model of each module, as Studio objects (§5 to §7).
- The calculations: stock balance, moving average, reorder point, cost roll-up, MRP netting, OEE, variances and job work pending (§8).
- The India rules for GST invoices, challans, job work, e-way bills and e-invoices (§9). Each one carries "verify on gst.gov.in".
- The accounting boundary and the voucher export (§10).
- The core gaps that the modules need, each as a contribution point for every app (§3.2).
- The ladder, the slices and their tasks (§13).

### 1.2 Non-goals

1. **No statutory ledger.** No chart of accounts, trial balance, balance sheet, GSTR return, TDS return or year-end close. `ai_studio.md` §1.2 item 8 (line 58) holds: accounting stays in Tally and Zoho Books.
2. **No filing with the government.** An e-invoice (IRN) or an e-way bill through a licensed GSP stays behind a flag that is off. Its turn-on is an owner act (§9.5).
3. **No second item, party, invoice or task store.** The catalog product, the CRM company, the CRM invoice (CRX-3c) and `pm_tasks` own those rows.
4. **No v1 bloat.** These stay out:
   - phantom BOMs, variants, by-products and engineering change orders
   - APS optimizers, SPC, FMEA and PPAP
   - RFQ comparison and blanket orders
   - wave picks, putaway rules and landed cost
   - predictive maintenance and IoT links
5. **No multi-plant and no multi-company stock.** One org is one company. A second GSTIN of the same company is a location attribute (§9.2).
6. **No marketplace mechanics.** `app_marketplace.md` owns the listing, the install, the overlay and the merge. This spec only adds listings.
7. **No HR, payroll or service-business variant.** Old task 2849 (service variants) is dropped. K5 and K10 stay out.

---

## 2. Terms

| Term | Meaning |
|---|---|
| **Item** | A catalog product that has a stock facet. A service product has no facet |
| **Stock facet** | The `item_stock` object, one record for each stockable product. It holds the unit, the tracking mode and the reorder data |
| **Location** | A place that holds stock: a warehouse, a bin, in transit, a job worker, quarantine or scrap |
| **Ledger entry** | One row of the `stock_ledger` object. It holds a signed quantity and a signed value for one item at one location |
| **Posting** | One action that writes the ledger entries of one document, such as a goods receipt, all or none |
| **Party** | A CRM company in the role of customer, vendor or job worker |
| **Voucher** | A double-entry record that the export sends to Tally Prime or Zoho Books |
| **Listing** | One app of the template registry (`app_marketplace.md` §5) |

---

## 3. How the modules sit on the blocks

### 3.1 The blocks that the modules use

**D257 (2026-12-05).** The Manufacturer pack of `company_model.md` §3.6 binds each object of this package to a company type. From ONT-3e, each object declares `company_type` in its manifest.

Each module is a projection over the blocks of `building_blocks.md` §2. The state is the state on `main` on 2026-11-30.

| Need | The block and its seam | State |
|---|---|---|
| Records and fields | Studio objects (`infra/postgres/323_studio_objects.sql`, `gateway/studio/objects_store.py`). 24 field types (`acb_common/studio_fields.py`) | V |
| Money | The `money` type: minor units (paise) and a currency, below 10^15 | V |
| Quantity and units | The `quantity` type (decimal text and a unit). C24a keeps the units on each quantity field. No shared unit table exists | V dark (C24a) |
| Links and lines | The `relation` type and the `lines` of C13 | V (C13) |
| Document numbers | The `autonumber` type, such as `GRN-0042` (C15a, task 2345) | V dark |
| Status flows | The `state_machine` rule (C6) | V dark |
| Formulas and roll-ups | `formula` (C7a) and `rollup` (C7b, one hop only) | V dark |
| No negative stock | The `group_sum_min` rule (`studio_rules.py:154`). It groups by one or two hot fields of a key type: text, email, select, number, date, datetime or, from OPM-1, relation (`KEY_TYPES`, `studio_rules.py`). The summed field is a number, not money | V dark (C1b) |
| Sums for a view | C2b: sum, count and average by one hot field, 50 groups at most (`studio_query.py`). A record read stops at offset 10,000 | V dark |
| Hierarchy | C18, depth 20 at most | V dark |
| Logic modules | B4a: `MODULES` (`gateway/studio/logic/__init__.py:78`, empty), `apply_writes` all or none, `STUDIO_LOGIC_ORGS`. A module reads through the caller's view, and reads and writes only the objects of its own package (`logic/apply.py:111-113`, `:214-221`). A proposed write is a Studio record write only | V dark (B4a, task 1216) |
| Install of a ready app | `create_from_template` over `studio_templates/` (`routes/studio/packages.py`) | V dark |
| Approval of a batch | B4b, the batch approval card | P (B4b, open) |
| Tasks | `pm_tasks`, through the Projects door | V |
| Approvals and "Needs you" | The waiting seam (`routes/shell/waiting.py`) | V |
| Nudges | A finding kind (`finding_contract`, fence `test_finding_contract.py`), sent by My Day and Reach | V |
| Files | `artifacts`, and the record files of migration 523 | V |
| Knowledge | SOP pages in Knowledge (`knowledge_base.md` §5) | V |
| The product | The CRM product catalog (CRX-3a, D205.7): a Studio object `product` of the system package `crm` (OPS-Q4, decided) | OPM-1b, task 4609 (§13) |
| Party GST fields | `contributes.fields` on a CRM company, stored in `package_field_value` (`package_host.md` §8.3, D238.3 rule 2) | V dark, back end only. No screen shows them until PKG-14b (task 2321) |
| A panel on a host record | `record.panel` (`package_host.md` §8.5) | P (PKG-14b, task 2321) |

### 3.2 The gaps, each a contribution point for every app (D207.8)

A standard app gets no private table or hook. So each gap below becomes a part of the core that any app may use.

| Gap | The contribution | Row |
|---|---|---|
| No object kind refuses an update or a delete | An object option `append_only`: a new column `studio_objects.append_only boolean NOT NULL DEFAULT false`. The store and a database trigger refuse an update and a delete of its records. The trigger lets a delete through when it comes from a foreign-key cascade (`pg_trigger_depth() > 1`) or from `purge_records` under the setting `studio.purge`. `purge_records` sets it transaction-local (`set_config(..., true)`) and resets it after each chunk. The setting is not a privilege boundary, because any app-role SQL can set it. So an uninstall and an org removal still work. The option is one-way: `sync_objects` refuses to turn it off. `drop_object` and `sync_objects` refuse to drop an append-only object that holds records. Only the package delete and the purge path may remove them | OPM-1a |
| Nothing limits who writes an object | An object option `writer`: the name of one logic module. The store refuses a create, update or delete of such a record from any path except the apply step of that module. It is one new keyword argument of `apply_writes`, and only `logic/apply.py` passes it (a fence fails on any other caller). The store checks it, and the database does not. A form, the chat and the MCP write through the module's action only | OPM-1a |
| A module reads through the caller's view and with no lock, so a computed rate can go stale (B4a) | A module option `lock: "org"`. `_run_logic` (`routes/studio/invoke.py`) takes `lock_org` (`objects_store.py:2184`) first, then runs the module, then writes, in one transaction. A module under the lock has a deadline of 2 s, and then it refuses with `store_busy`. A B4b card approves the input of a posting, never its computed values. The module computes them at apply time | OPM-1c |
| No aggregate reader for a module | None needed. The module keeps a balance cache, `stock_balance`, in the same batch as the ledger (§5.4) | OPM-1c |
| A module writes only its own package | OPS Rungs 1 to 3 are one package (§3.4). A write across packages is a later contribution | none now |
| A module cannot create a task | A proposed write of kind `task`, which the apply step sends through the Projects create path as the member, in the same transaction | OPM-5 |
| `MODULES` is empty | The first first-party logic modules: `ops_post_stock`, then `ops_bom_rollup` and `ops_mrp` | OPM-1c, OPM-4, OPM-6 |
| A write batch holds 50 records at most (B4a) | The module counts writes, not lines. A receipt line writes 3 rows (entry, balance, valuation), and a transfer line writes 4 or 5. A posting whose writes pass 50 refuses with `posting_too_large`, until the B4a cap decision. That is 10 transfer lines that also round, 12 transfer lines, or 16 receipt lines. A reversal of a posting near the cap can pass 50 and then refuses too | OPM-1c, B4c |
| A hot field budget of 16 for each object and 96 for each org | C10c (task 3094) raised the budget from 8 and 24 after a measure, on 2026-12-01. The objects of Rungs 1 to 3 use 17 hot fields (§5.9) | C10c |
| One exclusive lock for each org, with a 1 s `store_busy` limit | OPM-1c measures the time of a posting of 50 writes under the lock, and records it on C10c | OPM-1c |
| No catalog product | OPS-Q4 decides who builds it, and when | OPM-1b |
| The store does not check a relation to an object of another package | A shared check in `objects_store._run_steps`. Each new id of a relation to an object of a system package (today `crm.product`) must name a record that the member can read. A core CRM target and a member package wait for REL-R4 (task 3385) | OPM-1f |
| A relation is not a key type, so `unique` cannot keep one stock item for each product | `relation` joins `KEY_TYPES` for `unique` and `group_sum_min`. The key is the id in the form of `relation_key`, the text that the hot row holds in `v_text`, never the JSON of the value. The field must be hot and hold one value. Fence: `test_studio_rules.py` | OPM-1 |

### 3.3 The rules that hold the modules together

1. **Each act is an action.** A view, the chat, the MCP and a workflow use the same catalog action (`building_blocks.md` §3.2 rule 1).
2. **Each act has a chat twin** (fence `test_chat_parity.py`).
3. **A balance comes from the ledger.** No person edits an on-hand, receivable or payable field. The balance cache has one writer, the posting module, and a test proves that it equals the ledger sum.
4. **A document never changes after its posting.** A correction posts a reversal and a new document.
5. **A definition change does not change open work.** A work order holds a snapshot of its BOM version.
6. **A logic module only proposes.** A person approves its writes (`ai_studio.md` §3.7).
7. **Money is in paise.** Each entry rounds half-up to one paisa. A rounding entry zeroes the value of an item whose quantity is zero.

### 3.4 Why one package

A logic module reads and writes only the objects of its own package (B4a). A goods receipt of Procurement must post to the ledger of the Foundation, and a work order must post consumption. So OPS Rungs 1 to 3 ship as one package, `operations`, with one listing. Each module is a group of pages and actions in it. When a write across packages exists as a contribution, the package may split. OPM-14 then decides the set.

---

## 4. The modules

| Id | Module | What a member does | Rung | Old task |
|---|---|---|---|---|
| OPM-1 | Foundation | Items with a stock facet, units, locations, party fields, the ledger, batches and serials, moving-average value | OPS 1 | 2825 |
| OPM-2 | Inventory | Stock views, transfers, adjustments with approval, reorder rules and nudges, cycle counts | OPS 2 | 2826 |
| OPM-3 | Procurement | Purchase requests, approvals, purchase orders, goods receipts, vendor bills, three-way match, vendor on-time | OPS 2 | 2827 |
| OPM-4 | BOM | BOMs with versions, where-used, cost roll-up | OPS 3 | 2832 (folded) |
| OPM-5 | Production | Work orders as tasks, material issue, production receipt | OPS 3 | 2833 (folded) |
| OPM-6 | MRP-lite | The MRP run proposes purchase orders and work orders | OPS 4 | 2834 (folded) |
| OPM-7 | Shop floor | Job cards on a phone, labels, scans | Later | 2835 (folded) |
| OPM-8 | Quality | Inspections, NCR, CAPA, quarantine | Later | 2841 (folded) |
| OPM-9 | Maintenance | Assets, PM schedules, breakdown jobs, downtime, OEE | Later | 2842 (folded) |
| OPM-10 | Costing | Standard cost, actual cost of a work order, variances, margin | OPS 5 | 2843 (folded) |
| OPM-11 | Orders and dispatch | Sales orders, delivery notes, challans, the e-way bill record | OPS 4 (orders), Later (dispatch) | 2844 (folded) |
| OPM-12 | Job work | Job work challans, returns, ageing, ITC-04 data | Later | 2846 (folded) |
| OPM-13 | Operational accounting | Vendor bills and payments, receipts, ageing, the voucher export | OPS 5 | 2847 (folded) |
| OPM-14 | The Manufacturing set | An admin turns on the set of standard apps together (MKT-14, MKT-4) | Later | 2848 (folded) |
| OPM-15 | Reserved | Dropped: service-business variants | none | 2849 (dropped) |
| OPM-16 | Evals | The chat answers stock, shortage and cost questions on a fixed test org | Later | 2850 (folded) |
| OPM-17 | Guides | Knowledge SOP pages and the app guides | Later | 2851 (folded) |

"Folded" means that the board audit of 2026-11-12 (task 3030) moved the task into the Later note of epic 2819. Each folded row gets a new task when its rung is planned in detail (§13).

---

## 5. The Foundation (OPM-1)

### 5.1 The item: the catalog product and its stock facet

The catalog product holds what a sale needs: name, SKU, HSN or SAC code, GST rate, sale unit and price. It is the Studio object `product` of the system package `crm` (OPM-1b). This spec reads it through one hot relation field, `product` (target `crm.product`).

In v1 the member types the product id in the form, because the form shows a relation as an id box. The store checks that each new id names a product of the org that the member can read (OPM-1f). Else the write refuses with 422 `field_invalid` on `product`. The hot row holds the id, so `product` carries the `unique` rule (§3.2). The loader of OPM-1d takes each id from the CRM door.

The stock facet `item_stock` holds what stock needs. One `item_stock` record exists for each stockable product (rule `unique` on the hot relation `product`). The member writes `name`, the title of the record.

| Field | Type | Notes |
|---|---|---|
| `name` | text | The title of the record. The member writes it |
| `product` | relation | Hot, required, `unique`. The one link to the catalog |
| `kind` | select | raw, semi-finished, finished, consumable, spare |
| `base_unit` | select | The stock unit, from the UQC codes of the product (§5.1). No shared unit table exists |
| `uqc` | select | The GST unit code (NOS, KGS, MTR and the rest). Verify the list on gst.gov.in |
| `tracking` | select | none, batch, serial |
| `valuation` | select | moving_average. FIFO is Later |
| `reorder_point`, `reorder_qty`, `safety_stock` | number | In the base unit |
| `lead_time_days` | number | For the reorder point and MRP |

A person edits `item_stock`. The totals of an item over all own locations live in `item_valuation`, which has `writer: ops_post_stock`: `item`, `item_key` (hot, `unique`), `on_hand_qty`, `stock_value` and `avg_rate`. The moving average (§8.2) reads and writes it.

`unit_conversion` holds the other units of one item: `item_stock`, `unit`, `factor` (base units in one such unit).

### 5.2 The party

A party is a CRM company (`crm_companies`, `infra/postgres/144_crm.sql:76`). The Foundation adds these fields to it with `contributes.fields` (D238.3 rule 2): `gstin`, `state_code`, `party_roles` (customer, vendor, job worker), `payment_terms_days`. 

The party fields have no save hook. So the GSTIN check runs in the submit action of the first document that names a party (OPM-3). A GSTIN has 15 characters, and its first two are the state code. Until PKG-14b, no screen shows the fields, and a private install shows them only to its installer.

A contact stays a CRM contact. A document that names a party holds its id in a text field, `party_id`. Its submit action checks the id through the CRM door, because the store does not resolve a relation to a CRM company.

### 5.3 The location

`location` holds these fields:

- `name`, and `parent` (C18 hierarchy: a warehouse, then a bin)
- `kind`: own, in_transit, job_worker, quarantine or scrap
- `gstin`, when the company holds more than one
- `party_id`, for a job worker location

**No negative stock in v1.** The ledger refuses a posting that takes the stock of an item at a location below zero. An org setting that allows negative stock is Later.

### 5.4 The stock ledger and the balance cache

`stock_ledger` is an object with `append_only` true and `writer: ops_post_stock` (OPM-1a).

| Field | Type | Hot | Notes |
|---|---|---|---|
| `entry_no` | autonumber | no | `SL-000001` |
| `posted_at` | datetime | no | The time of the posting |
| `item` | relation to `item_stock` | no | For the record page |
| `location` | relation to `location` | no | For the record page |
| `item_key`, `location_key` | text | yes | The ids of the item and the location, for the rule |
| `qty` | number | yes | Signed, in the base unit |
| `value` | money | no | Signed, in paise |
| `rate` | money | no | The rate of this entry |
| `batch`, `serial` | relation | no | When the item tracks them |
| `kind` | select | no | opening, receipt, issue, transfer_out, transfer_in, adjustment, consumption, production_receipt, rounding, reversal |
| `posting_id` | text | yes | One id for all the entries of one posting. Hot, so a reversal finds them past 5,000 ledger rows |
| `source` | text | no | `<object>:<record id>` of the document |
| `reverses` | relation to `stock_ledger` | no | Set on a reversal only |

The rule `group_sum_min` over `qty`, grouped by `item_key` and `location_key`, with `min` 0, refuses negative stock. It runs under the org lock, so two postings at once cannot pass it together.

`stock_balance` is the cache that the views read. It has `writer: ops_post_stock`, and it is not append-only. One record exists for each item at each location: `item`, `location`, `item_key`, `location_key`, `balance_key` (hot, `unique`, the two ids), `qty`, `value`, `last_entry_no`. The module updates it in the same batch as the ledger entries. A test proves that each cache row equals the ledger sum after each posting kind.

The module writes `item_key`, `location_key` and `balance_key` from the record ids. No person types them. A relation is a key type now (§3.2). **OPM-1c keeps the text keys.** Only the module writes them, from the same ids as the links, in one write.

### 5.5 Batch and serial

`batch`: `item`, `batch_no`, `mfg_date`, `expiry_date`, `supplier_lot`. `serial`: `item`, `serial_no`, and a hot text key `item_serial` (the item id and the serial number) with the rule `unique`. A batch on a ledger line must be a batch of that item, and an item that tracks batches needs one on each line. Serial tracking posts from a later slice: until then, `ops_post_stock` refuses an item that tracks serial numbers, and a line with a serial (`bad_input`).

### 5.6 The posting module `ops_post_stock`

One first-party logic module (B4a), registered in `MODULES` with `lock: "org"` and `flag: ops_apps_allowed`. It is the only writer of `stock_ledger`, `stock_balance` and `item_valuation`. It takes one posting, with the record ids of the item and the location:

```
{kind, source, lines: [{item, location, qty, rate?, batch?, serial?, to_location?}]}
```

1. `_run_logic` (`routes/studio/invoke.py`) checks the module flag first. An org off `OPS_APPS_ORGS` gets `source_not_open`, also for a copy of the listing under another id. The catalog does not list the module for such an org (`routes/studio/actions.py`).
2. `_run_logic` takes `lock_org`, then runs the module. The lock is re-entrant, so `apply_writes` takes it again with no wait. A busy lock answers 503 `store_busy`.
3. A deadline of 2 s starts at the lock. The reader passes the time left as `budget_s`. After the module returns and before `apply_writes`, a run past the deadline refuses with `store_busy`.
4. The module reads `item_valuation` and `stock_balance` rows by an equality filter on a hot key (`item_key`, `balance_key`). A new `reader.get` reads one record by id. With it, the module checks that each `item` and `location` exists, and reads the kind of the location.
5. v1 posts only at a location of kind `own`. Another kind refuses.
6. It computes each entry by §8.2, and returns the ledger entries, the new balance rows and the new item totals. `apply_writes` writes them in one batch, all or none, under the lock. It writes the record ids, in their `relation_key` form, to `item_key` and `location_key`, and `item:location` to `balance_key`.
7. A module refuses with a typed `ModuleRefused`. Its code comes from a closed list: `posting_too_large` (the writes pass 50), `bad_input`, `unknown_item`, `unknown_location` and `location_kind`. Today any exception of a module becomes `logic_failed`.
8. A reversal finds the entries of a `posting_id`, which is a hot field. It posts the negative of each entry, sets `reverses`, and updates the cache.
9. **The key (OPM-1e-1, task 4846).** A posting takes an optional `key`, a UUID. With a key, the posting uses the lower-case form of the key as its `posting_id`. So each spelling of one UUID gives one id. Without a key, the module makes an id, as the OPM-1d loader needs. A reversal takes no key. A key that is not a UUID, such as `<id>:rev`, refuses `bad_input`.
   - **The client.** The client makes one key for each open form. It keeps the key on a resend. It makes a new key after a success or an edit.
   - **The first read.** Under the org lock, before any other read, the module reads `stock_ledger` by that `posting_id`. 100 entries or more refuse `posting_too_large`. With no entry, the module posts as it does without a key.
   - **The signature.** The module compares two multisets of entries, so the order of the lines does not count. An inward line gives (kind, item, location, +qty, rate in paise, batch). An outward line gives (kind, item, location, -qty, no rate, batch). A transfer line gives `transfer_out` at `location` with -qty, and `transfer_in` at `to_location` with +qty. Both have no rate. Each stored entry except `rounding` gives the same tuple.
   - **The decision.** Equal multisets and an equal `source` make a replay. An empty `source` is equal to no `source`. Each other posting with the key refuses `bad_input`.
   - **The answer.** A posting that passes answers `{"writes": [...], "posting_id": <id>, "replayed": false}`. A replay writes nothing and answers `{"writes": [], "posting_id": <key>, "replayed": true}`. A replay writes the one call-level `app_audit` row, with `writes: 0` and `replayed: true`. It sends no record event. A preview answers the same keys, with `preview: true`.
   - **The contract.** A module may return a `ModuleResult`: its writes and a reply (`logic/__init__.py`). Each reply key must be in the `reply_keys` of the module. Each value is a bool, or a str of 64 characters or fewer. `apply.py` refuses each other reply with `logic_bad_output`. A reply holds ids and names, never a record value.
10. The objects `stock_ledger`, `stock_balance` and `item_valuation` declare no row rule (`access`), so the caller's view hides no row of them. A row rule on them is refused by the listing test of OPM-1.

### 5.7 The views of the Foundation

The Foundation has three views. "Stock by location" is a table of `stock_balance` with a location filter. The others are the ledger of one item and the movement form (receipt, issue, transfer, adjustment). OPM-1e builds the movement form. Each submit calls the action of `ops_post_stock` with its own key (§5.6 item 9).

The OPM-1e audit (2026-12-01) found three gaps in the shared Studio view blocks. A form submits only to `object:<x>.create` (`viewBlocks.ts`), not to a `logic:` action. A form has no lines group and no field that shows by a condition. A table has no row button. These are capabilities of every app, so WS-STU owns them (D207.8). OPM-1e-2 waits for them.

WS-STU built the form part on 2026-12-02 (task 4848, `ai_studio.md` row D32). A form that submits to a logic action takes `inputs`, a `lines` group and a `when` on an input. It sends a client `key`.

WS-STU built the row button on 2026-12-03 (task 4849, `ai_studio.md` row D33). A table view takes `row_actions`. Each one runs a declared action, with each arg bound to a field of the row as `row.<field>`. An action that can write asks first.

For the ledger, the arg `reverses` takes `row.posting_id`, and `fixed` sends `kind: "reversal"`. The Reverse button needs both, because `ops_post_stock` takes a reversal only with that kind. OPM-1e-2 (task 4729) adds the Reverse button to `operations.json`.

### 5.8 Opening stock

The pilot loads its items and its opening stock from a CSV file. Until C11 (the Studio CSV import) lands, OPM-1d adds a loader with a dry run. The loader writes products, facets and one `opening` posting for each location, through the same module.

### 5.9 The hot field budget of Rungs 1 to 3

| Object | Hot fields | Count |
|---|---|---|
| `stock_ledger` | item_key, location_key, qty, posting_id | 4 |
| `stock_balance` | balance_key, item_key, location_key | 3 |
| `item_stock` | product | 1 |
| `item_valuation` | item_key | 1 |
| `location` | parent (C18 needs it hot) | 1 |
| `serial` | item_serial | 1 |
| `purchase_request` | status | 1 |
| `purchase_order` | status, party_id | 2 |
| `bom` | product (a hot relation) | 1 |
| `work_order` | status | 1 |
| The catalog product (OPS-Q4) | sku | 1 |
| **Total** | | **17 of 24** |

---

## 6. Inventory and procurement (OPM-2, OPM-3)

### 6.1 Inventory (OPM-2)

| Object | Fields |
|---|---|
| `transfer` | `from_location`, `to_location`, `lines` (item, qty, batch), `status` (draft, in_transit, received). A transfer between two GSTINs is a sale (§9.2) and refuses to post until OPM-11 lands |
| `adjustment` | `location`, `lines` (item, qty change, reason), `status` (draft, waiting, approved, posted). An approval goes through the waiting seam |
| `stock_count` | `location`, `counted_at`, `lines` (item, batch, counted qty, system qty), `status`. Posting a count posts the difference as an adjustment |
| `reorder_rule` | Lives on `item_stock` (`reorder_point`, `reorder_qty`) |

**The reorder nudge (OPM-2b).** A daily workflow finds each item where available plus on-order is at or below the reorder point (§8.3). It emits one finding of kind `ops_reorder` for each location, with the item list. My Day and Reach deliver it inside their cap. The owner of the location gets it, through the one nudge router.

### 6.2 Procurement (OPM-3)

| Object | Fields |
|---|---|
| `purchase_request` | `requested_by` (person), `needed_by`, `lines` (item, qty, note), `status` (draft, submitted, approved, rejected, ordered) |
| `purchase_order` | `po_no` (autonumber), `party_id` (the vendor, §5.2), `lines` (item, qty, rate, GST rate, promised date), `total` (formula), `status` (draft, waiting, approved, sent, part_received, received, closed). A PO above the org's limit waits for its approver (a `state_machine` guard and the waiting seam) |
| `goods_receipt` | `grn_no`, `purchase_order`, `location`, `received_at`, `lines` (item, qty, batch, serial, accepted, rejected), `status` (draft, posted). The post calls `ops_post_stock` with kind `receipt`. A rejected qty goes to the quarantine location |
| `vendor_bill` | `party_id`, `bill_no`, `bill_date`, `lines` (item, qty, rate, tax), `total`, `match_status` (§8.4), `due_date` |

**Three-way match (OPM-3b).** A vendor bill matches when each line agrees with its PO line and its receipt, inside the tolerance (§8.4). A mismatch waits in "Needs you" for the buyer.

**Vendor on-time.** A view shows, for each vendor, the share of receipt lines that arrived on or before the promised date.

---

## 7. BOM, production and the later modules

### 7.1 BOM (OPM-4)

| Object | Fields |
|---|---|
| `bom` | `product` (the finished or semi-finished item), `version` (number), `basis_qty`, `status` (draft, active, archived), `lines` (component item, qty, unit, scrap percent) |

One active version exists for each product (a `unique` rule over a key that the module fills). An edit of an active BOM makes a new draft version. A cycle check refuses a BOM that contains its own product at any depth. The module `ops_bom_rollup` (read only) explodes the tree and returns the cost roll-up (§8.5), because C7b sums one hop only.

### 7.2 Production (OPM-5)

| Object | Fields |
|---|---|
| `work_order` | `wo_no`, `product`, `qty`, `bom_snapshot` (the lines of the BOM version at release, as JSON in a long text field), `bom` (relation), `location`, `planned_start`, `planned_end`, `task` (the id of its task in `pm_tasks`), `status` (draft, released, in_progress, done, cancelled), `good_qty`, `reject_qty` |

**A work order is a task.** On release, `ops_release_work_order` proposes a write of kind `task` (§3.2): title, assignee, dates and a link back. The apply step creates it through the Projects create path as the member. The task shows in Projects, My Day and Calendar (D52 to D54). The work order holds the task id. When `record.panel` lands (PKG-14b), the task shows the work order in a panel.

**Material issue.** An issue posts `consumption` entries for the snapshot lines, times the qty. A backflush issues them at the production receipt.

**Production receipt.** It posts `production_receipt` for the good qty, at the cost of the consumed material (§8.6), and moves the work order to done.

### 7.3 The later modules, in one line each

- **OPM-6 MRP-lite.** `ops_mrp` reads demand (open sales orders), supply (stock, open POs, open work orders) and the BOMs. It proposes planned purchase orders and work orders on one B4b card. It needs B4b and B4c.
- **OPM-7 Shop floor.** Job cards on a phone with start, stop, good and reject. Labels carry a signed short id. It needs D24 and D25.
- **OPM-8 Quality.** Inspection plans, inspections at receipt, NCR with a disposition, CAPA as tasks. A failed inspection moves the batch to quarantine through the ledger.
- **OPM-9 Maintenance.** Assets (C18 tree), PM schedules, breakdown jobs as tasks, downtime, OEE (§8.7). A spare part is an item.
- **OPM-10 Costing.** Standard cost from the roll-up, actual cost of a work order, price and usage variances, margin by product and order (§8.6).
- **OPM-11 Orders and dispatch.** `sales_order` (OPS Rung 4, as MRP demand), then delivery notes, the challan print and the e-way bill record (§9).
- **OPM-12 Job work.** Challans to a job worker location, returns, ageing and the ITC-04 data export (§9.3).
- **OPM-13 Operational accounting.** Receipts and payments against invoices and bills, ageing, party statements and the voucher export (§10).
- **OPM-14 The Manufacturing set.** One preset turns on OPM-1 to OPM-5 together (MKT-4, MKT-14).
- **OPM-16 Evals.** A fixed test org and ten questions, such as "what is short for next week".
- **OPM-17 Guides.** SOP pages in Knowledge and the guide of each app.

---

## 8. The calculations

Each formula names its home: a rule, a view sum or a logic module. All quantities are in the base unit.

### 8.1 Stock balance

- `on_hand(item, location) = Σ qty` of the ledger entries (C2b sum).
- `value(item, location) = Σ value`.
- `available = on_hand − reserved`. `reserved` is the open demand of released work orders and sales orders. It is 0 until OPM-5.

### 8.2 Moving average (per item, over all own locations)

The module computes in `Decimal`, and rounds half-up to whole paise (`rhu`). Each qty becomes `Decimal(str(qty))`.

```
receipt:  in_value    = rhu(qty × rate)
          stock_value += in_value,  on_hand += qty
          avg_rate    = rhu(stock_value / on_hand)   when on_hand > 0
issue:    out_value   = rhu(out_qty × stock_value / on_hand)
          out_value   = stock_value                  when out_qty = on_hand
transfer: no change of rate. The two entries carry the same value
```

Check: 10 at 10000 paise and 10 at 11000 paise give 210000 / 20 = 10500 paise (₹105). An issue of 5 then posts −52500 paise (−₹525).

A location value is an allocation. The moving average is one rate for each item, over all own locations. So the value of one balance row is a share of the item value. That share can fall below 0 after ordinary postings, while the item total stays sound. An example: receive 10 at A at 10 paise and 10 at B at 1000 paise. Then issue 9 at A.

The stock view shows qty × `avg_rate` for each location, not the stored row value. A rate for each location is Later (review of OPM-1c).

When `on_hand` is 0 or less, `avg_rate` keeps its last value. An item can reach qty 0 with a value that is not 0. Then the module posts a `rounding` entry at each balance row that holds a rest. That entry has qty 0 and the rest as a negative value.

A reversal can leave a value that no stock carries. Example: receive 10 at ₹100 and 10 at ₹1000, issue 5, then reverse the second receipt. The rule `group_sum_min` checks the qty only. So in v1 the module refuses a posting that leaves stock on hand with a value below 0 (`reversal_blocked`). It also refuses a posting that leaves no stock with a value other than 0. A re-valuation at the current average is an owner choice for later.

The input refuses a qty of 0 or less, a receipt with no rate, and a currency other than INR (`bad_input`). The module signs each qty. An issue past the balance fails at the rule `group_sum_min` (422). Home: `ops_post_stock`.

### 8.3 Reorder point

```
reorder_point = avg_daily_usage × lead_time_days + safety_stock
reorder when  available + on_order ≤ reorder_point
```

`avg_daily_usage` is the issued qty of the last 90 days divided by 90. A person may type a fixed `reorder_point` instead. Home: the OPM-2b workflow.

### 8.4 Three-way match

For each bill line: `qty_bill ≤ qty_received` and `|rate_bill − rate_po| ≤ tolerance × rate_po`. The default tolerance is 2 percent, an org setting. `pending = ordered − received` for each PO line.

### 8.5 Cost roll-up and explosion

```
child_gross = parent_qty × line_qty × (1 + scrap%)
unit_cost   = Σ child_gross × child_unit_cost / basis_qty   (recursive, cycle check)
```

The child unit cost is the moving-average rate. OPM-10 adds labour, overhead and a subcontract charge.

### 8.6 Actual cost and variances (OPM-10)

```
wo_cost        = Σ consumed value + labour + overhead
unit_cost      = wo_cost / good_qty
price_variance = (actual_price − std_price) × actual_qty
usage_variance = (actual_qty − std_qty) × std_price
margin         = net_invoice − unit_cost × qty
```

### 8.7 MRP netting (OPM-6)

Per item, per weekly bucket, in low-level-code order:

```
net = gross − (on_hand + scheduled_receipts − safety_stock)
if net > 0: planned_qty = round_up(net, MOQ or lot)
            release_date = need_date − lead_time
            child gross += planned_qty exploded through the BOM
```

### 8.8 OEE (OPM-9)

```
availability = (planned_time − downtime) / planned_time
performance  = (ideal_cycle_time × count) / run_time
quality      = good / total
OEE          = availability × performance × quality
MTBF = operating_time / failures     MTTR = repair_time / failures
```

### 8.9 Job work pending (OPM-12)

`pending = sent − returned_finished − returned_scrap − written_off`, for each challan line. `ageing = today − challan_date`. The view warns at 300 days for inputs (§9.3).

---

## 9. India rules

⚠️ **Each rule below is a claim of the research of 2026-11-11. Nobody checked it on the source.** Before a slice builds a rule, a person checks it on gst.gov.in or the CBIC text. The slice records the date and the source. Each line carries "verify on gst.gov.in".

### 9.1 The GST invoice

A tax invoice holds the GSTIN of each side and the place of supply. Each line holds its HSN or SAC, the taxable value and the tax. The tax is CGST plus SGST when the supplier state equals the place of supply. It is IGST when they differ. Verify on gst.gov.in.

**Owner:** the CRM invoice (CRX-3c). The Operations apps read the invoice, and never write a second one.

### 9.2 Delivery challan and transfers

- A delivery challan covers goods that move with no sale: a job work, a sample, a return. Verify on gst.gov.in (Rule 55).
- A transfer between two GSTINs of one company is a taxable supply and needs an invoice. A transfer inside one GSTIN needs none. Verify on gst.gov.in.

### 9.3 Job work and ITC-04

- A principal sends inputs to a job worker under a challan (Section 143). No tax falls due if the inputs return within 1 year, and capital goods within 3 years. Verify on gst.gov.in.
- The principal reports the movements in ITC-04. Its period depends on turnover. Verify on gst.gov.in. OPM-12 exports the data only, and files nothing.

### 9.4 E-way bill

A consignment above INR 50,000 needs an e-way bill (Rule 138). Verify on gst.gov.in. OPM-11 keeps an e-way bill record (number, date, vehicle) that a person types. The generation stays behind the flag of §9.5.

### 9.5 E-invoice and the GSP flag

- An e-invoice (IRN) is due above an aggregate turnover of INR 5 crore. A cut to INR 2 crore was proposed and not notified as of June 2026. The reporting window differs by turnover band, and the sources conflict. Verify on gst.gov.in.
- Generation through a licensed GSP stays behind the flag `OPS_GSP_ORGS` (new, default empty). It needs live government credentials. So the turn-on and the credentials are **OWNER-GATE** (`work_plan.md` §6).

---

## 10. The accounting boundary (OPS-Q1)

### 10.1 What Metorite keeps

| Area | What | Owner |
|---|---|---|
| Receivables | Sales invoices, receipts, ageing, reminders | CRM (CRX-3c) for the invoice. OPM-13 for receipts and ageing |
| Payables | Vendor bills, payments, ageing, a TDS flag on a bill (a flag only) | OPM-3, OPM-13 |
| Stock value | The ledger value (§8.1) | OPM-1 |
| Cost and margin | §8.5, §8.6 | OPM-10 |

A payment record says that a payment happened. It moves no money. Metorite holds no money (D174.3).

### 10.2 The voucher export (OPM-13)

1. **Tally Prime first.** A member picks a month. Metorite builds one XML file of vouchers. The Tally voucher types are `Sales`, `Purchase`, `Receipt`, `Payment` and `Journal`. A journal carries stock, WIP and the cost of goods sold. The member imports the file in Tally Prime. The file path needs no connector. A write through the local link (`integrations_console.md` §3.8.9, rung 3, task 3664) comes later.
2. **Zoho Books second.** The export posts the same vouchers through the Zoho Books API, on the connection of `api_connections.md`. That connection reads only today, so a write is a new slice.
3. **Ledger names.** An org maps each voucher line to a ledger name of its books, once. The export refuses a line with no mapping.
4. **No double export.** Each voucher holds its export id and date. A second export of the same month skips it, unless a person asks for a re-export.

The XML format is a claim of the research. OPM-13 checks it against the Tally Prime documentation first, and records the source.

---

## 11. Shell manifest

Each module is a Studio app, so each joins the shell through its listing manifest (D89, R9). No app adds a sidebar pane. The apps show under Apps after an org turns them on (MKT-14).

| Field | Value |
|---|---|
| `team` | `operations` |
| `feature` | `studio`, and the flag `OPS_APPS_ORGS` (new, default empty) gates the listings |
| `blurb` | Stock, buying and production for a manufacturer |
| `jobs` | `receive-goods` ("Receive goods", the movement form `movement`, OPM-1e-2), `new-purchase-request` ("New purchase request"), `check-stock` ("Check stock", field `q`), `release-work-order` (OPS Rung 3) |
| `search` | The Studio source of `search_company` (`retrieval/sources.py`). No new provider |
| `needs` | An adjustment, a PO or a bill match that waits on the member, through the waiting seam |
| `cards` | The `ops_reorder` finding on My Day |
| `agent` | Mira, through the catalog actions of each app. Each write shows one card |

The apps mount no palette, bell, assistant rail or ⌘K listener. **Fences:** `src/lib/shell/seams.test.ts`, `tests/unit/test_shell_manifests.py`, `tests/unit/test_chat_parity.py`.

---

## 12. Ties to the other apps

| App | The tie | Rule |
|---|---|---|
| CRM | The product (OPS-Q4), the company as party, the invoice (CRX-3c), and the won deal as a sales order (OPM-11, CRX-13) | One store for each. The ops apps read through the CRM door |
| Projects | A work order and a maintenance job are tasks | `pm_tasks` only (D52) |
| Knowledge | SOPs, checklists and work instructions are pages. A work order links its page | No SOP text in an ops object |
| WhatsApp | A reorder nudge or an approval may reach a member through Reach. A vendor message is Later and uses the bot layer (`whatsapp_bots.md`) | One outbound voice (D103) |
| Integrations | Tally and Zoho Books connections | `integrations_console.md`, `api_connections.md` |
| App Store | The listings, the install, the overlay and the update | `app_marketplace.md` |

---

## 13. The ladder and the slices

**The rungs** (D211, R10). Each rung has a demo task with the tag `Demo`, and each slice has the tag `OPS Rung N`. Rungs 1 to 3 are cut into slices. Rungs 4 and 5 have one line each and a demo task, and their slices get tasks at the re-plan. A rung after its demo is planned again with what the demo taught.

| Rung | The demo | Demo task | Slices |
|---|---|---|---|
| **OPS 1** | Fracktal's items show their stock at each location. A member records a goods receipt, and the stock and its moving-average value change through the ledger. A reversal undoes it | 4616 | OPM-0, OPM-1a, OPM-1b, OPM-1, OPM-1c, OPM-1e, OPM-1d |
| **OPS 2** | A purchase request becomes an approved PO. A receipt with a batch posts stock. A vendor bill matches, and a mismatch waits in "Needs you". A low item gives a My Day nudge | 4617 | OPM-2, OPM-2b, OPM-3, OPM-3b |
| **OPS 3** | A printer BOM rolls up its cost. A work order shows as a task in Projects, issues its parts and adds the finished printer to stock | 4618 | OPM-4, OPM-5 |
| **OPS 4** | The shortages of next week turn into proposed purchase orders and work orders on one approval card | 4620 | OPM-11 (orders), OPM-6, B4b, B4c |
| **OPS 5** | One month of Fracktal's vouchers imports into Tally Prime from one file | 4621 | OPM-10, OPM-13 |
| **Later** | Shop floor, quality, maintenance, dispatch, job work, the set, evals and guides | none | OPM-7, OPM-8, OPM-9, OPM-11 (dispatch), OPM-12, OPM-14, OPM-16, OPM-17 |

**Tier** follows `next-ticket.md` step 1b. **Gate:** AGENT-SAFE means that an agent builds it, and the merge path of `contributor_playbook.md` §6 applies. A HIGH slice and a slice that edits the Studio store wait for the owner's "Approve the merge". Each flag flip is the owner's act.

| Id | Rung | Tier | What | Depends on | Gate | Done when | Fence | Task |
|---|---|---|---|---|---|---|---|---|
| OPM-0 | OPS 1 | LOW | This spec, its INDEX row, the K3 and K4 pointers | D207 | AGENT-SAFE | The doc fences pass. The spec-auditor returns GO for OPM-1 | `test_index_completeness.py`, `test_doc_names_resolve.py` | 2824 |
| OPM-1a | OPS 1 | HIGH | **Merged, dark (PR 3228, migration 568).** The object options `append_only` and `writer`: the manifest keys, the column, the store refusals, and the trigger in a new migration (§3.2) | none | AGENT-SAFE. Shared seam: the owner approves the merge | An update or a delete of a record of an append-only object fails at the store and at the database, as the app role. An uninstall still purges its records, and an org removal still cascades. `drop_object` refuses an append-only object that holds records. After a purge, a direct DELETE in the same transaction still fails. `sync_objects` refuses to turn the option off. A create from a form or the chat on an object with a `writer` fails, and the same create from that module's apply step passes. Other objects keep update and delete. Company B reads no row of company A | `test_studio_append_only.py` and `test_studio_append_only_r8.py` (new), `test_tenant_coverage.py`, `test_studio_manifest.py` | 4608 |
| OPM-1b | OPS 1 | HIGH | **Merged, dark (PR 3269, `99076ffa8`). No migration.** The catalog product: a Studio object `product` of the system package `crm` (D205.5, D205.7). `ensure_system_package(db, "crm")` makes one `apps` row per org, owned by `system:crm`, as the anchor of its Studio objects. The admin list, admin delete and pause leave out `system:` owners, and no member path may create one. Dark `GET` and `POST /crm/products` behind `CRM_PRODUCTS_ORGS`, gated by the CRM chain, not by `feature:studio`. Fields: `sku` (hot, unique), `name`, `hsn_sac` (coded, 4, 6 or 8 digits), `gst_rate` and `unit` (pinned lists, verify on gst.gov.in). No price (FO-30, CRX-3a). In Mirror mode the create refuses with 409. v1 has no edit, no delete, and `POST /crm/reset` keeps products | OPS-Q4 (decided: option a) | AGENT-SAFE. Shared seam: the owner approves the merge | A product saves. A second product with the same SKU is refused. Two `ensure` calls give one `apps` row and one object. An admin cannot list, delete or pause the crm package. A static test fails when any repo manifest other than crm declares `product`. Company B reads no product of company A. With the flag off, the routes answer 404 before any check of the request. A CRM member without `feature:studio` lists products | `test_crm_product_r8.py`, `test_crm_product_owner.py`, `test_crm_mirror_readonly.py`, `test_tenant_coverage.py` | 4609 |
| OPM-1 | OPS 1 | HIGH | **Merged, dark (PR 3289, `7a0b2d1fa`). No migration.** The `operations` listing in `studio_templates/` (`operations.json`, `TEMPLATE_IDS`), Foundation part: the 8 objects of §5.1 to §5.5. `stock_ledger` is `append_only`. `stock_ledger`, `stock_balance` and `item_valuation` have the writer `ops_post_stock` and no `access` rule. The action `post_stock` is `logic:ops_post_stock`. The rules `group_sum_min` and `unique`, and the hierarchy on `location`. `product` is a hot relation to `crm.product` with `unique` (a relation is a key type, §3.2), and the location has no typed key. `contributes.fields` on `crm.company`. The views: a table of `stock_balance` with a location filter, a detail of `item_stock` with a table of its ledger, and a form for each object that a person edits. A new flag `OPS_APPS_ORGS` filters the listing in `list_app_templates` and `create_from_template`, and `_publish_draft` refuses a draft with its id. No migration | OPM-1a, OPM-1b | AGENT-SAFE | `validate_manifest` passes with a catalog that holds `logic:ops_post_stock`. With a test module of that name, an R8 install with `create_from_template` passes. With the real, empty `MODULES`, the publish refuses until OPM-1c, so no real org installs early. The hot count stays at §5.9. A write that takes a group below zero is refused. A form create of a ledger, balance or valuation row is refused. A second stock item of one product is refused. A copy of the listing with `access` on those objects fails the listing test. The party claims show on `crm.company`. With the flag off, the list leaves out `operations`, and the install answers 422 | `test_ops_listings.py` and `test_ops_listings_r8.py` (new, in `r8.must_run`), `test_studio_templates.py` (amended: its catalog, its `uses` check and its route list must accept a listing with a logic action), `test_package_field_values.py`, `test_studio_rules.py` | 2825 |
| OPM-1c | OPS 1 | HIGH | **Merged, dark (PR 3305, `5fce0b8d4`). No migration.** `ops_post_stock` in `MODULES` (§5.6, §8.2): a pure math function, the posting kinds, the moving average in paise, rounding, the balance cache and reversal. The module contract gains `lock: "org"`, `flag` and a typed `ModuleRefused` with a closed code list. The reader gains `get(object, id)`. `_run_logic` takes the lock and checks the flag and the 2 s deadline. `posting_id` becomes hot. v1 posts only at locations of kind `own`. The fences `test_the_registry_ships_empty` and `test_r8_with_the_real_empty_modules_the_publish_refuses` change to the new truth, and stay | OPM-1 | AGENT-SAFE. Shared seam (the apply step): the owner approves the merge | A receipt of 10 at ₹100 and 10 at ₹110 gives a rate of ₹105. An issue of 5 posts −₹525. Two postings at once give the right sum. Each balance row equals the ledger sum. A reversal returns the qty and the value. A posting of 50 writes passes, and one of 51 refuses with `posting_too_large`. A module past its 2 s deadline refuses with `store_busy`. An unknown item id refuses. An org off the flag gets `source_not_open`, also on a copy of the listing under another id | `test_ops_stock_post.py` (pure math) and `test_ops_stock_post_r8.py` (new, in `r8.must_run`), `test_studio_logic.py`, `test_studio_logic_r8.py`, `test_ops_listings_r8.py` | 4610 |
| OPM-1e-1 | OPS 1 | HIGH | **Merged, dark (PR 3395, `3dbc8efd9`). No migration.** The key of §5.6 item 9 in `ops_post_stock`: an optional `key` sets the `posting_id`, a replay writes nothing and answers `replayed: true`, other lines with the same key refuse `bad_input`. No migration (`posting_id` is hot) | OPM-1c | AGENT-SAFE. HIGH: the owner approves the merge | Two posts with one key give one posting, also when they run at once. A post with no key behaves as before. A key with other lines refuses. A replay writes no record and no event | `test_ops_stock_post_r8.py`, `test_ops_stock_post.py` | 4846 |
| OPM-1e-2 | OPS 1 | STANDARD | **Built, dark (2026-12-04, task 4729). No migration.** The view `movement` submits to `post_stock`. Its inputs are `kind` and `source`. Its lines are item, location, qty, direction, rate, batch and to_location. `direction` shows for an adjustment, `to_location` for a transfer, and `rate` for a receipt and an adjustment. A `when` names one select, so an adjustment out shows the rate too. The door refuses a rate there with the one `bad_input` sentence, which names no field. A receipt with no rate gets the same sentence. Before the flag flip, task 5173 (OPM-1e-3) gives `bad_input` a field and a next step, and task 5174 (OPM-1e-4) makes the Reverse copy name the whole posting. The view `ledger` is a table of `stock_ledger` with a Reverse row action. A reversal row shows the button too, and the module refuses it. The job "Receive goods" opens `movement`. Spec text: the movement form (§5.7) in `operations.json`: kind, and lines of item, location, qty, rate (inward only), batch, to_location (transfer) and direction (adjustment). A ledger table with a "Reverse" button on each row. The §11 job `receive-goods`. UI only. It shows the `message` of each refusal and adds no code map | OPM-1e-1, and the two WS-STU view capabilities of §5.7 (a form that submits to a logic action, with lines and a shown-when field, and a row action on a table) | AGENT-SAFE | A receipt and a transfer from the form show in the stock view. A resend posts once. A refusal shows its words. Captures in light mode, compact density and 390 px | `test_ops_listings.py`, `viewBlocks.test.ts` | 4729 |
| OPM-1d | OPS 1 | STANDARD | **Merged, dark (PR 3308, `e2c7e4ac1`). No migration. OPM-1f builds the item-form half.** The CSV loader for items and opening stock, with a dry run (§5.8): `gateway/studio/ops_opening_load.py` and `scripts/ops_opening_load.py` (`--org`, `--member`, `--file`, `--dry-run`, `--rate-in`). It takes one row for each item and location. It writes through the CRM `add_product` path of OPM-1b, `create_record` of `item_stock` and `location`, and one `opening` posting for each 16 lines of a location, through `ops_post_stock`. It refuses an org that `OPS_APPS_ORGS` or `CRM_PRODUCTS_ORGS` does not list. The module sets the `posting_id`, so a second run finds each opening by its ledger entry. A batch cell refuses until a later slice. **The item form** half needed a check in the store (D207.8, OPS-Q5). OPM-1f builds it | OPM-1c | AGENT-SAFE for the loader. OWNER-GATE for a load into the pilot org on production | The loader and the item form refuse a product id that `/crm/products` does not list. A dry run of a test file lists each product, facet and opening entry, and writes nothing. A real run writes them once. A second run writes nothing new | `test_ops_opening_load_r8.py` (new), `test_ops_opening_load.py` (new) | 4611 |
| OPM-1f | OPS 1 | HIGH | **Built, dark (branch `opm1f-relation-check`). No migration and no flag.** `objects_store._check_cross_relations` and `_CROSS_TARGETS_SQL` run after the writes. A batch of 50 creates runs 1 resolve and 1 read. It took 12 to 41 ms more in four runs on the dev box (about 100 ms with no check). **Audited 2026-12-01: GO-NARROWED.** A shared check in the Studio store for each relation to an object of a system package (OPS-Q5 option a). **The covered fields.** A relation field is covered when its `to` is `<app>.<object>` and `packages_store.SYSTEM_MANIFESTS[<app>]` declares `<object>`. Today that is `crm.product` only. **Not covered (non-goal).** A core CRM target such as `crm.company` or `crm.account` is not a Studio record. A target in a member package needs a naming and read rule. REL-R4 (task 3385) owns both, and they behave as before. A relation inside one package behaves as before. **The values.** A create checks each value of a covered field. An update checks a value only when its id changes, as `_line_moves` does, so an old dangling id never blocks another edit. A null value, a delete and a derived roll-up check nothing. A `many` field checks each id. **The id form.** `studio_fields.relation_key` normalizes each id. A value that is not a UUID refuses before any SQL. **The resolve.** The check reads the anchor row of `system:<app>` with the predicates of `_SYSTEM_GET_SQL`, through a function-level import. It never calls `ensure_system_package`, because that call writes and takes the `apps` row lock after the org lock. A missing anchor row refuses. It does not pass. **The read.** The check reads the target as `Viewer(email)` with no roles, through `scope_for` and the row rule of the target object, with `_LINE_PARENTS_SQL` or `_LINE_PARENTS_SCOPED_SQL` and the target package id. It never uses `_parent_scope` or the owner shortcut of the source package. With no roles, a row rule of the target object does not bind row by row here. A grant on the target object refuses every writer until REL-R4 (task 3385). The store does not read `feature:crm`, the CRM access rule or `CRM_PRODUCTS_ORGS`. REL-R4 (task 3385) owns those gates. **The refusal.** `FieldError(<key>)` with one fixed text for a missing, hidden, deleted, malformed or other-org id. The text never holds the id. The door answers 422 `field_invalid`. **The place.** In `_run_steps`, after the writes, beside `_check_line_parents`, under the one deadline of the batch. **The cost.** A batch with no covered field that changes runs no new statement. Any other batch runs 1 resolve statement and 1 read for each target object, inside the shared deadline wrapper of the batch. No migration and no flag. Each covered target is in a dark listing today. **Accepted gap.** A member without `feature:crm` can learn by a write whether a product id exists in the own org. The ids are random UUIDs. It stays until REL-R4 answers | OPM-1b, OPM-1 | AGENT-SAFE. Shared seam: the owner approves the merge | A create or an update with a covered id that names no record refuses with 422 `field_invalid`, and `fieldErrors` names the key. A live record passes, and its upper-case id passes too. A record of another org refuses with the same text. A record that the row rule of the target object hides refuses with the same text. A relation inside one package, `crm.company` and `crm.account` behave as before. An update that keeps a dangling id passes. The `operations` item form refuses an unlisted product id. A batch of 50 creates runs at most 2 statements of the check: 1 resolve and 1 read. The shared deadline wrapper of the batch adds 6 more, as for each other check. The PR records the time | `test_studio_cross_package_relation_r8.py` (new, in `r8.must_run`), `test_ops_listings_r8.py`, `test_crm_product_r8.py`, `test_ops_stock_post_r8.py`, `test_ops_opening_load_r8.py` (add to `r8.must_run`), `test_studio_row_rules.py` | 4736 |
| OPM-1e-3 | OPS 1 | STANDARD | **Built, dark (2026-12-04, branch `opm1e34-refusal-reverse`, task 5173). No migration and no flag.** A `bad_input` of a logic module names the input and the next step. A validator of the input model raises `logic.InputProblem` with a path and one fixed sentence. `apply.input_problems` maps each pydantic error to `fieldErrors`: `key`, or `<lines key>.<index>.<key>`. A pydantic error type takes a fixed sentence of `apply._TYPE_TEXTS`, and the text of pydantic never leaves. A plain `ValueError`, a text that does not fit and a key out of the name grammar name no input. Then the one fixed sentence stays. The `message` is the first sentence, after `Line <n>:` for an input of a line. `PostInput._fits` names its input for each check. The logic form shows each sentence under its input on its line (`formModel.logicFieldErrors`). A line input that does not show goes to the status line as `Line <n>` | OPM-1e-1 | AGENT-SAFE. Shared seam (the door and the logic contract) | A receipt with no rate shows the sentence under Rate on its line. Each other case of task 5173 names its input. A refusal with no named input keeps the fixed sentence. No refusal holds a value of the body | `test_studio_logic.py`, `test_ops_stock_post.py`, `formModel.test.ts`, `StudioLogicForm.test.tsx` | 5173 |
| OPM-1e-4 | OPS 1 | STANDARD | **Built, dark (2026-12-04, branch `opm1e34-refusal-reverse`, task 5174). No migration and no flag.** A row action takes two optional keys (`ai_studio_rows/D33.md`). `subject` is `row.<field>`, and the question names the row by that field. A relation shows its title, never its id. `confirm_text` is one line of plain text, at most 160 characters, on a button that asks. It takes the place of the default sentence. The ledger Reverse of OPM-1e-2 sets `subject: "row.item"` and a `confirm_text` that says the whole posting reverses. PR 3705 carries that template change. A way to hide the button on a reversal row is not in this slice | OPM-1e-2, D33 | AGENT-SAFE. Shared seam (the manifest grammar) | With the new keys, the question of Reverse says the whole posting reverses and names the item by its title, not a UUID. A2 refuses a manifest with a bad `subject` or `confirm_text` | `test_studio_manifest.py`, `test_studio_manifest_ts_parity.py`, `test_studio_consent.py`, `test_studio_contract.py`, `StudioRowAction.test.ts` | 5174 |
| OPM-2 | OPS 2 | STANDARD | The Inventory listing: transfers, adjustments with approval, stock counts, the stock views (§6.1) | OPM-1c | AGENT-SAFE | A transfer posts two entries of equal value. An adjustment waits in "Needs you" and posts after the approval. A count posts only the difference | `test_ops_inventory_r8.py` (new), `test_waiting_seam_r8.py` | 2826 |
| OPM-2b | OPS 2 | STANDARD | The reorder workflow and the `ops_reorder` finding (§6.1, §8.3) | OPM-2 | AGENT-SAFE | An item at its reorder point gives one finding for its location. An item above it gives none | `test_finding_contract.py`, `test_ops_reorder.py` (new) | 4612 |
| OPM-3 | OPS 2 | STANDARD | The Procurement listing: purchase requests, POs with the approval by amount, the PO views (§6.2) | OPM-1 | AGENT-SAFE | A PO above the limit waits for its approver. A PO below it goes to approved. A PR makes a PO with its lines | `test_ops_procurement_r8.py` (new) | 2827 |
| OPM-3b | OPS 2 | HIGH | Goods receipt through `ops_post_stock`, the vendor bill, the three-way match, vendor on-time (§6.2, §8.4) | OPM-3, OPM-1c | AGENT-SAFE | A receipt posts stock and updates the PO pending qty. A bill within 2 percent matches. A bill above it waits in "Needs you". A rejected qty lands in quarantine | `test_ops_receipt_r8.py` (new), `test_ops_match.py` (new) | 4613 |
| OPM-4 | OPS 3 | STANDARD | The BOM listing, versions, the cycle check, where-used and `ops_bom_rollup` (§7.1, §8.5) | OPM-1 | AGENT-SAFE | A three-level BOM rolls up to the expected cost. A BOM that contains itself is refused. An edit of an active version makes a new draft | `test_ops_bom.py` (new), `test_ops_bom_r8.py` (new) | 4614 |
| OPM-5 | OPS 3 | HIGH | Work orders with a BOM snapshot, the proposed write of kind `task` (§3.2), material issue, backflush, production receipt (§7.2). Shared seam: the owner approves the merge | OPM-4, OPM-1c | AGENT-SAFE | A released work order has one task. An edit of its BOM changes no open work order. A production receipt posts the finished item at the consumed cost | `test_ops_work_order_r8.py` (new), `test_chat_parity.py` | 4615 |

**The flags.** `OPS_APPS_ORGS` (new, `flag_registry.py`, default empty) gates the listings. The apps also need `STUDIO_ORGS`, `PACKAGE_HOST_ORGS` and `STUDIO_LOGIC_ORGS`. `OPS_GSP_ORGS` stays off (§9.5).

**Order.** OPM-1a and OPM-1b first, side by side. Then OPM-1, OPM-1c and OPM-1d. On OPS Rung 2, OPM-2 and OPM-3 run side by side, then OPM-2b and OPM-3b. On OPS Rung 3, OPM-4, then OPM-5.

**Migrations.** OPM-1a adds one. The listings add none, because a Studio object needs no table. Take the next free number at build time, reserve it with `reserve_number`, and check it again at merge (R1). It is expand only (R6).

**Rows of other specs that the rungs need.** None for the install of OPS Rungs 1 to 3, which use `create_from_template`. MKT-6 and MKT-14 (`app_marketplace.md`) give the one-step install from Apps later. C10c (task 3094) if the hot budget runs out. B4b and B4c (`ai_studio.md`) for OPS Rung 4. CRX-3c for the invoice of OPS Rung 5.

---

## 14. Verification commands

Each slice runs the commands of its fences, and the affected tests. A test file that a row marks as new does not exist yet. An R8 file skips without a database, and a skip is not a pass. Add each new R8 file to `r8.must_run` in `tests/fences.json`.

```bash
# OPM-0 (this spec)
timeout 300 uv run pytest tests/unit/test_index_completeness.py tests/unit/test_doc_names_resolve.py -q
node .claude/hooks/ste-lint.mjs project-docs/specs/operations_apps.md

# OPS Rung 1
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_studio_append_only.py tests/unit/test_studio_append_only_r8.py tests/unit/test_studio_manifest.py tests/unit/test_tenant_coverage.py -q
timeout 600 uv run pytest tests/unit/test_studio_templates.py tests/unit/test_ops_listings.py tests/unit/test_package_field_values.py -q
timeout 600 uv run pytest tests/unit/test_ops_stock_post.py tests/unit/test_ops_stock_post_r8.py tests/unit/test_ops_opening_load_r8.py -q

# OPM-1f
timeout 900 ~/lanes/r8run timeout 540 uv run pytest tests/unit/test_studio_cross_package_relation_r8.py tests/unit/test_ops_listings_r8.py tests/unit/test_crm_product_r8.py tests/unit/test_ops_stock_post_r8.py tests/unit/test_ops_opening_load_r8.py -q -p no:xdist -rs
timeout 900 ~/lanes/r8run timeout 540 uv run pytest tests/unit/test_studio_objects_r8.py tests/unit/test_studio_objects_batch_r8.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_logic_r8.py -q -p no:xdist -rs
timeout 600 uv run pytest tests/unit/test_studio_row_rules.py tests/unit/test_crm_product_owner.py tests/unit/test_studio_fields.py tests/unit/test_studio_append_only.py tests/unit/test_ops_listings.py -q

# OPS Rung 2 and 3
timeout 900 uv run pytest tests/unit/test_ops_inventory_r8.py tests/unit/test_ops_reorder.py tests/unit/test_finding_contract.py tests/unit/test_waiting_seam_r8.py -q
timeout 900 uv run pytest tests/unit/test_ops_procurement_r8.py tests/unit/test_ops_receipt_r8.py tests/unit/test_ops_match.py -q
timeout 900 uv run pytest tests/unit/test_ops_bom.py tests/unit/test_ops_bom_r8.py tests/unit/test_ops_work_order_r8.py tests/unit/test_chat_parity.py -q

# Every slice
timeout 2400 uv run python scripts/affected_tests.py --run
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell
```

---

## 15. Current file paths

Read on 2026-11-30 at `a083cd9f8`.

| What | Path |
|---|---|
| The Studio object tables | `infra/postgres/323_studio_objects.sql` (and 327, 422, 431, 435, 444, 524) |
| The one object writer | `apps/services/gateway/gateway/studio/objects_store.py` (`apply_writes`, `sync_objects`, `query_records`) |
| Field types, hot types and the budget | `packages/acb_common/acb_common/studio_fields.py` (`HOT_TYPES`, `MAX_HOT_PER_OBJECT`) |
| Rule kinds and key types | `packages/acb_common/acb_common/studio_rules.py` (`GROUP_SUM_MIN` at line 154, `RULE_KINDS` at line 162, `KEY_TYPES` at line 193, `MAX_WRITES_PER_BATCH` at line 120) |
| The manifest and `ObjectDef` | `packages/acb_common/acb_common/studio_manifest.py` |
| Logic modules and apply | `apps/services/gateway/gateway/studio/logic/__init__.py` (`MODULES`, `ModuleResult`), `apps/services/gateway/gateway/studio/logic/apply.py` (`apply_proposed_writes`, `unwrap`) |
| The posting module and its key | `apps/services/gateway/gateway/studio/logic/ops_post_stock.py` (`run`, `_signature`, `_stored_signature`) |
| The logic door, its answer and its audit row | `apps/services/gateway/gateway/routes/studio/invoke.py` (`_run_logic`, `_logic_answer`, `_audit_detail`) |
| The org lock and the purge | `apps/services/gateway/gateway/studio/objects_store.py` (`lock_org`, `purge_records`) |
| The logic flag | `apps/services/gateway/gateway/routes/studio/flags.py` (`STUDIO_LOGIC_ORGS`) |
| The template registry | `packages/acb_common/acb_common/studio_templates/` (8 listings today, among them `spares` and `purchase_requests`) |
| The CSV import code | `apps/services/gateway/gateway/studio/csv_import.py` (C11 is open) |
| CRM companies and contacts | `infra/postgres/144_crm.sql` (`crm_companies` at line 76, no GSTIN column) |
| Extension values | `apps/services/gateway/gateway/package_host/field_values.py` |
| Flags | `packages/acb_common/acb_common/flag_registry.py` |

**The two listings `spares` and `purchase_requests`.** They are small templates with their own item and request objects. `spares` has an editable `on_hand`, which breaks §3.3 rule 3 for an ops org. **Decision:** both stay as small templates for an org with no `operations` app. The `operations` listing declares a setup item that flags an installed `spares` app and points to its CSV export, as input to the OPM-1d loader. No ops slice reads or writes their objects.

---

## 16. Conflicts that this spec settles

| Text | Its rule | The change |
|---|---|---|
| `ai_studio.md` K3 (task 1221, merged into 2826) and K4 (task 1222, folded) | First-party templates with their own items | **Replaced.** OPM-1 to OPM-6 build them over the one catalog. The K3 and K4 rows and their §14 lines now point here |
| `ai_studio.md` §1.2 item 8, no general ledger | Accounting stays in Tally and Zoho Books | **Holds** (OPS-Q1) |
| `ai_studio.md` worked example "stock move (the ledger)" as a plain object | A ledger as an ordinary object | **Narrowed.** The ledger is an append-only object (OPM-1a) |
| `ai_studio_rows/B4c.md`, "OPM-6, task 2834" | A deleted task number | OPM-6 gets a new task at the OPS Rung 4 re-plan |
| The epic text "ships through the marketplace" | An install from the store | **Amended by D207.7.** A standard app turns on from Apps |

---

## 17. Owner questions

| Id | Question | Recommendation | State |
|---|---|---|---|
| OPS-Q1 | Operational accounting with a Tally and Zoho Books export, not a statutory ledger? | Yes | **Decided 2026-11-11 (D207.5)** |
| OPS-Q2 | Is the item the CRM catalog product with a stock facet? | Yes | **Decided 2026-11-11 (D207.6)** |
| OPS-Q3 | The pilot and the first modules? | Fracktal Works, with inventory, procurement, BOM and production | **Decided 2026-11-11 (D207.6)** |
| OPS-Q4 | D205.5, D205.7, D207.6 and D238.3 settle where the product lives: a Studio object of the CRM. They do not settle who builds it, or when. CRX-1 (task 2734), the seam that lets the system package `crm` own Studio objects, waits on CRX-0 (task 2733). Both are in Backlog, and task 2825 waits on 2734. Who builds the product, and when? | (a) **Recommended:** WS-OPS builds it now as OPM-1b (task 4609). It builds the narrow part of the CRX-1 seam and the `product` object. CRX-0 and CRX-1 later adopt and extend both. (b) Wait for CRX-0 and CRX-1, and stop OPS Rung 1 until then | **Decided 2026-12-01: option (a)** (owner, task 2824, answer `59e76e58`) |
| OPS-Q5 | The item form takes a typed product id, and the store does not check that `/crm/products` lists it. A check needs a hook in the store that resolves a relation to another package. D207.8 bars a private hook. Who builds the check, and when? | (a) A shared relation check in the store, for each cross-package relation, with the CRX-1 seam. (b) A picker for the product in the form, so a member never types an id (UI only, no refusal in the store). (c) Leave it: only the loader and the CRM door create products, and a bad id shows as an empty name | **Decided 2026-12-01: option (a)** (owner, task 4611, answer `079e7a66`). OPM-1f (task 4736) builds it |

---

## 18. Research

Two records hold the research of 2026-11-11: `project-docs/research/2026-11-epic-research/marketplace_and_operations_inventory.md` (§3 and §7) and `project-docs/research/2026-11-epic-research/marketplace_and_operations_prior_art.md` (Parts B and C).

**The traps that this spec meets.**

1. A hand-edited balance destroys trust. The ledger is append-only, and a balance is a sum (§3.3 rule 3).
2. A BOM edit must not change open work. A work order holds a snapshot (§7.2).
3. Compliance creep. Statutory accounting, e-invoice and ITC-04 carry change by notification and liability. This spec keeps an export and a flag that is off (§9, §10).
4. A second item or party store. The product and the company are the one store (§5.1, §5.2).
5. V1 bloat. §1.2 item 4 names what stays out.
6. A transfer between two GSTINs is a sale (§9.2).
7. Re-keying is the real pain of an Indian SME, so the voucher export carries the value (§10.2).

**Could not verify.** Nobody fetched a vendor page for Part B, so this spec cites no vendor feature as a fact. These items need a check before a slice relies on them:

- All feature claims for ERPNext, Odoo, Katana, MRPeasy, Fishbowl, Tally, Zoho Inventory, UpKeep, Fiix and Limble.
- ITC-04 periodicity and format, and the job work limits of 1 year and 3 years.
- The IRN reporting window (the sources say 7 or 30 days).
- The e-invoice threshold (INR 5 crore, a cut to INR 2 crore proposed only).
- The e-way bill limit of INR 50,000 and Rule 138.
- The Tally Prime XML import format, and the Zoho Books API scope for a write.
- The list of GST unit codes (UQC).
- The date of the audit-trail rule of the Companies Act.

---

## Changelog

- **2026-11-30, OPM-0 (task 2824).** First version, by the contributor lane `ishaan-ops`. It maps the folded tasks to their ids, adds the append-only ledger and the posting module as core contribution points, and asks OPS-Q4.
- **2026-12-01, OPM-1 repair round 1 (task 2825).** A relation is a key type (§3.2). `item_stock` keeps `unique` on the hot relation `product`, and gets a `name`. `product_key` and `location.location_key` are gone, so the package holds 10 hot fields and Rungs 1 to 3 hold 16. The publish route refuses the listing for an org off `OPS_APPS_ORGS`.
- **2026-12-01, OPM-1 build (task 2825).** The `operations` listing, Foundation part, is built and gated by `OPS_APPS_ORGS`. Its publish refuses until OPM-1c registers `ops_post_stock`. The stock table filters by the hot `location_key` chip of the list bar. The ledger of an item shows in the Related tab of its record page.
- **2026-12-01, OPM-1c repair round 1 (task 4610).** A posting that leaves a value with no stock refuses with `reversal_blocked` (§8.2). The module checks a batch against its item, and refuses serial tracking until a later slice (§5.5). An object with a `writer` takes no `access` grant with a row filter or a `hide`. Repair round 2 keeps a grant that reads all rows. The listing needs `STUDIO_LOGIC_ORGS` too. The movement form is the new row OPM-1e (task 4729).
- **2026-12-01, OPM-1c build (task 4610).** `ops_post_stock` is in `MODULES`, dark behind `OPS_APPS_ORGS`. The math is a pure function. An adjustment line takes `direction` (in or out), and an inward line takes a rate. A reversal takes `reverses`, the posting id that it undoes. Its own posting id is that id with `:rev`, so a second reversal refuses. The text keys stay (§5.4). On the R8 slot, a posting of 50 writes held the org lock for 161 milliseconds. `last_entry_no` stays empty, because the module does not know the entry number before the write.
- **2026-12-01, OPM-1f build (task 4736).** The store checks each new id of a relation to `crm.product` after the writes of a batch. A missing, hidden, deleted, malformed or other-org id refuses with one text. The item form, the chat, the CSV import and the loader all get the check. No migration and no flag.
- **2026-12-01, OPM-1f audit (task 4736).** The audit narrows the row. The check covers the objects of a system package, and today that is `crm.product`. A core CRM target and a target in a member package wait for REL-R4 (task 3385). The row names the read rule, the refusal, the place, the cost and the changed-only rule. OPM-1a to OPM-1d are merged.
- **2026-12-01, OPM-1e audit (task 4729): NO-GO, re-cut.** The row said "UI only". But the module has no key. The view blocks cannot submit to a logic action or put a button on a row. OPM-1e-1 (task 4846, HIGH) adds the key. OPM-1e-2 (task 4729) builds the form after OPM-1e-1 and two WS-STU view capabilities.
- **2026-12-01, OPS-Q5 decided (task 4611).** The owner chose option (a): a shared check in the store for every cross-package relation, with the CRX-1 seam. The new row OPM-1f (task 4736) builds it, and it completes the item-form half of OPM-1d.
- **2026-12-01, OPM-1d build (task 4611).** The loader and its CLI are built, dark. The loader writes products, facets, locations and `opening` postings for one org and one member. A dry run reads only, and rolls back the first catalog read. A second run finds each product by SKU, each facet by product, each location by name and each opening in the ledger. A location posts 16 lines at a time, so each posting stays under the cap of 50 writes. The module chooses the `posting_id`, so the `source` text carries the label `opening:<location id>:<n>`. The item-form check is not built (OPS-Q5). A load into the pilot org on production is OWNER-GATE.
- **2026-12-01, OPM-1c audit (task 4610).** The module gets a flag, a typed refusal and `reader.get`. The lock and the 2 s deadline sit in `_run_logic`. `posting_id` is hot (17 of 24). v1 posts at own locations only. §8.2 gives the paise arithmetic.
- **2026-12-01, OPM-1 audit (task 2825).** The OPM-1 row is narrowed: no migration, a test module until OPM-1c, the flag filter. `location` takes 2 hot fields (17 of 24). The form fills `product_key`. The GSTIN check moves to OPM-3, because the party fields have no save hook.
- **2026-12-01, OPM-1b (task 4609).** The owner decided OPS-Q4: option (a). The OPM-1b row now holds the design of its spec audit. The OPM-1a and OPM-1b states are recorded. Two corrections: the product row of §3.1 named no task, and no shared C24a unit table exists.
- **2026-11-30, during the OPM-1a build.** The module names use `_` (`ops_post_stock`), because the manifest name grammar has no dot.
- **2026-11-30, after the spec audit (NO-GO for OPM-1a and OPM-1).** Hot text keys for the rules, because a relation is not a key type. No negative stock in v1. The trigger lets a cascade and a purge through. New: a `writer` option, the `stock_balance` and `item_valuation` caches, and the module lock. Also one package for Rungs 1 to 3 and the `task` write kind. The install uses `create_from_template`, `spares` is decided, and OPS-Q4 asks who and when.
