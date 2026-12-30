# Odoo Sales against the Metorite CRM

**Status: APPROVED by the owner on 2026-12-29 (D287), task 7188.** The owner approved the split of §3.
The owner then set the goal: Fracktal leaves Odoo step by step, and quotes and invoices move first.
The slices are in `specs/crm_complete.md` §16 and `specs/crm_connectors.md` §9.

## 1. The answer

**Build the path from quote to invoice in Metorite. Bring the Odoo history in from its export files. Quotes move as soon as they pass the test. Invoices move on 1 April 2027. Stock and the accounts stay in Odoo until a later step.**

- This plan sorts 46 features. It builds 24, holds 4 for later, leaves 10 in Odoo or the Operations apps for now, and leaves 8 out.
- The first 11 go into the two quote slices that the spec holds today (`crm_complete.md` 10g and 10h). Some of them are additions.
- Metorite adds two things that the Odoo docs and code do not show: versions of a quote, and a proposal that Mira drafts from research.
- We write our own code. Odoo Community is LGPL-3 and Odoo Enterprise is proprietary, so we copy no Odoo code.

## 2. What Fracktal has today

| Fact | Evidence, 2026-12-29 |
|---|---|
| The live Odoo is version 20.0 Enterprise | `GET /web/version` answers `20.0+e` |
| The chat reads Odoo through an MCP server named `odoo-test` | Gateway log, 05:58 to 08:54 UTC |
| It used five read tools: models, fields, context, search and group | The same log. No write tool shows |
| Six calls failed with 429 at 08:54 UTC, after several calls at one time | The same log |
| Fracktal uses the Native CRM of Metorite since 11 October 2026, so it can add products and prices | Task 5884, and the owner on 2026-12-29 |
| Fracktal has the Odoo Standard plan, which has no external API | The owner on 2026-12-29, and the Odoo API page |

**Not known:** if `odoo-test` is the live database or a test copy, and which Sales features the team uses.

## 3. The feature map

"Today" means Metorite on `main`. A slice id in "Today" means that a spec exists and the code does not, unless the row says built.

### 3.1 Build: the quote

| Odoo feature | Today | Decision |
|---|---|---|
| Quotation with lines | 10g | Build in 10g |
| Sections and notes between lines | None | Add to 10g |
| Line discount | 10g, more than 10% asks for approval | Build in 10g |
| Invoice address and delivery address | None on a quote | Add to 10g. The delivery state can set the GST type |
| GST: CGST and SGST, or IGST | 10g | Build in 10g |
| Expiry date | OI-6 holds the default | Add to 10g |
| Units of measure | `unit` on the product, built | Print it in 10g |
| Duplicate, cancel and versions | 10g names versions. The Odoo docs show no versions | Build in 10g |
| Send by mail | 10h | Build in 10h. Owner gate |
| Sign online | 10h | Build in 10h. Owner gate |
| Quote from a deal | 10g | Build in 10g |

### 3.2 Build: the format and the price

| Odoo feature | Today | Decision |
|---|---|---|
| Quote templates | None | Slice 10j |
| Optional products that the customer can add | None | Slice 10j |
| PDF with cover, product and footer pages | Document editor, AM-11 to AM-15 | Use the proposal (CON-11). No second PDF builder |
| Price lists by customer, quantity and date | One price for each product, currency and date, built | Slice 10k |
| Product variants | None | Slice 10l, after 10k |
| Margin on a quote | 10f-2, waits for C8b | Build in 10f-2 |

### 3.3 Build: the order and the money

| Odoo feature | Today | Decision |
|---|---|---|
| Confirm a quote as a sales order, then lock it | OPM-11, planned | Slice 10m. It gives OPM-11 its order record |
| Pro-forma invoice | None | Slice 10m |
| Advance payment, as a percentage or a sum | None | Slice 10n (CRX-3c) |
| Online payment | None | Slice 10n. Owner gate, because it moves money |
| Invoice for ordered or delivered quantity | None | Slice 10n |
| Sales reports and targets | 9a and 9c, built | Add quotes and orders as sources |
| Sales teams | CRM-M6, planned | CRM-M6 |

### 3.4 Later, when a customer asks

| Odoo feature | Reason to wait |
|---|---|
| Commissions | It needs invoices and payments first |
| Service contracts and renewals (Odoo Subscriptions) | Useful for annual maintenance contracts. Task 7127 holds the renewal quote |
| Milestones, time and materials | They need the invoice first |
| Credit limit warning | It needs the money that the customer owes. The books connection can give it |

### 3.5 Leave in Odoo for now, or build in the Operations apps

Stock, delivery notes, shipping charges, purchase orders, dropship, returns, packaging, accounting, e-invoice and e-way bill.
`specs/operations_apps.md` owns the Metorite version of these. The CRM shows their state on the deal and never holds a second copy of stock.

### 3.6 Leave out

Web shop, marketplace connectors (Amazon, Shopee, Lazada, TikTok), print on demand, loyalty points, gift cards, e-wallet, rental and combo meals.
They serve shops that sell to consumers. This plan is for companies that sell to companies, on a quote.

## 4. How the Odoo data comes in

**Use the export files of Odoo, not a live copy.** The Standard plan has no external API. The move is one-way, so a file is enough and costs nothing.

| Topic | Rule |
|---|---|
| Lists | An Odoo admin exports customers, products, price lists, quotes, orders, invoices and payments as Excel files. Each file keeps the External ID of Odoo |
| PDF files | The database backup of Odoo Online. A test must show that it holds the old PDF files |
| Import | The one import path of the CRM (6a in `crm_complete.md`), with a preview, a dry run and Undo |
| A second import | It updates by External ID and never makes a second record |
| Match | A customer that the CRM holds already is matched, and a person checks the doubtful ones |
| Big lists | Odoo warns that a large export can stop. Export one year at a time |
| Chat | The MCP server stays for live questions. It is not a way to copy the data |

**If Fracktal takes the Custom plan later,** the JSON-2 API and the copy engine of the Salesforce mirror (`CrmSource`) are the door. XML-RPC and JSON-RPC leave Odoo Online in version 21.1, so nothing uses them.

## 5. How a company leaves Odoo

**One system owns quotes and invoices for each company, and never two.** Two systems give two number series and two answers to "what did we bill?".

| Step | When | Odoo | Metorite |
|---|---|---|---|
| A. History | When the import is ready | Owns quotes, orders and invoices | Shows the old records on the customer and the deal |
| B. Quotes | As soon as 20 test quotes match to the paisa | Owns orders and invoices | Owns new quotes |
| C. Invoices | 1 April 2027 | Keeps the accounts, the stock and the old records | Owns new orders and invoices |
| D. Close | Later | Closed | Holds the old records. The accounts and the stock need their own plan |

- **Before step C,** 20 test invoices match to the paisa, and a last import runs after the last Odoo invoice of March.
- **From step C,** each finished invoice must reach the accounts in Odoo. With no API, Metorite makes one import file, and the accountant loads it. The Odoo pages do not say that an invoice can come in by file, so a test comes first.
- **1 April 2027** is the start of a financial year, so the invoice numbers start a new series. The owner chose it on 2026-12-29. The accountant confirms the series.

**What does not move yet.** The accounts, the bank matching, the GST returns and the stock.
`specs/operations_apps.md` says that Metorite does no statutory accounting. An owner decision must open that before step D.

## 6. The order of work

| # | Slice | The member can then | Waits for |
|---|---|---|---|
| 1 | OI-6a, task 7092 (in build) | Save the company details once | Nothing |
| 2 | 10g, task 7089 | Make a quote with sections, two addresses, GST and an expiry date | 1 |
| 3 | ODO-1, task 7205 | See the old Odoo quotes, orders and invoices of a customer in Metorite | The export files |
| 4 | 10m, task 7203 | Turn a won quote into an order, and print a pro-forma | 2 |
| 5 | 10n, task 7204 | Make a GST invoice, with an advance | 4 |
| 6 | 10h, task 7090 | Send a quote and get a signature | 2, and the owner |
| 7 | ODO-2, task 7206 | Give the accountant one file of new invoices for Odoo | 5 |
| 8 | ODO-3, task 7207, the switch | Stop making quotes in Odoo, then invoices on 1 April 2027 | 2 for quotes. 7 and the owner for invoices |
| 9 | 10j, 10k and 10l, tasks 7200 to 7202 | Use templates, price lists and variants | 2 |

Slices 2 and 3 share no file, so they can run at the same time.
A slice of row 9 moves in front of the switch if Fracktal uses that feature in Odoo each week.

## 7. Open questions

1. Is the yearly turnover above INR 5 crore? Then each B2B invoice needs an e-invoice number (IRN) from the government portal. `operations_apps.md` §9.5 keeps that off, and the switch waits for it.
2. Which Odoo Sales features does the team use each week?
3. Which number series do the first Metorite invoices use? The accountant confirms it.

## 8. Sources and limits

- **Docs:** the Odoo 19.0 and 20.0 pages under `https://www.odoo.com/documentation/20.0/applications/sales/sales.html`.
- **Code:** `https://github.com/odoo/odoo`, modules `sale`, `sale_management`, `sale_pdf_quote_builder`, `sale_margin`, `sale_loyalty` and `l10n_in_sale`.
- **API:** `https://www.odoo.com/documentation/19.0/developer/reference/external_api.html`.
- **End of XML-RPC:** `https://www.odoo.com/documentation/20.0/developer/reference/external_rpc_api.html`.
- **MCP:** `https://www.odoo.com/documentation/20.0/applications/productivity/ai/mcp_server.html`.
- **Plan and speed:** `https://www.odoo.com/pricing-plan` and `https://www.odoo.com/acceptable-use`.
- **Read in less detail:** Subscriptions, Rental, the marketplace connectors, returns and e-wallet.
- **Export and backup:** `https://www.odoo.com/documentation/20.0/applications/essentials/export_import_data.html` and `https://www.odoo.com/documentation/20.0/administration/odoo_online.html`.
- **Not tested:** an export of Fracktal, the content of the backup, and an import of invoices into Odoo.
- **Not found:** a page that states a hard number for the call limit.
