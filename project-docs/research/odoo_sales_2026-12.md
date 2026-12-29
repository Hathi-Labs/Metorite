# Odoo Sales against the Metorite CRM

**Status: APPROVED by the owner on 2026-12-29 (D287), task 7188.** The owner approved the split of §3.
The owner then set the goal: Fracktal leaves Odoo step by step, and quotes and invoices move first.
The slices are in `specs/crm_complete.md` §16 and `specs/crm_connectors.md` §9.

## 1. The answer

**Build the path from quote to invoice in Metorite. Copy the Odoo records in, read-only. Then switch quotes and invoices from Odoo to Metorite. Stock and the accounts stay in Odoo until a later step.**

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
| Fracktal mirrors Zoho CRM, so Metorite refuses a new product or price there | `crm_complete.md` 10f, tasks 806 and 2929 |

**Not known:** if `odoo-test` is the live database or a test copy, which Odoo plan Fracktal pays for, and which Sales features the team uses.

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

**Use the copy engine of the Salesforce mirror, with a third adapter: `crm_sources/odoo/`.** The seam is `CrmSource`, and Zoho and Salesforce use it today.

| Topic | Rule |
|---|---|
| Door | The JSON-2 API of Odoo. Not XML-RPC or JSON-RPC, which leave Odoo Online in version 21.1 |
| Chat | The MCP server stays for live questions. It is not for a bulk copy |
| Records, in order | Users and teams, customers, taxes, products, price lists, templates, leads, orders, invoices and payments |
| Changes | Read the records with a newer `write_date`, with a small overlap |
| Deletes | An id walk once a day, because `write_date` does not show a delete |
| Speed | One call at a time, and at most one each second. The use policy of Odoo asks for this |
| Key | A separate read-only user. A key lives for three months at most, so Metorite must remind the admin before it ends |
| Plan | Odoo gives the external API on its Custom plan only. One test call shows if Fracktal has it |
| Safety | The rules of MIR-12: company isolation, read grants and text as untrusted data |

## 5. How a company leaves Odoo

**One system owns quotes and invoices for each company, and never two.** Two systems give two number series and two answers to "what did we bill?".

| Step | Odoo | Metorite |
|---|---|---|
| A. Copy | Owns quotes, orders and invoices | Shows a read-only copy on the deal, and answers questions |
| B. Side by side | Still owns them | Makes the same 20 quotes and 20 invoices as a test. Each total must match to the paisa |
| C. Switch | Keeps the accounts, the stock and the old records | Owns new quotes, orders and invoices. Each finished invoice goes to the accounts in Odoo, after a person approves the card |
| D. Close, later | Closed | Holds the old records. The accounts and the stock need their own plan |

The switch works as the one from Zoho does: a final copy, a count check, and an admin who types the switch.
Fracktal must also leave the Zoho mirror before step C, because a mirror refuses new products and prices.

**What does not move yet.** The accounts, the bank matching, the GST returns and the stock.
`specs/operations_apps.md` says that Metorite does no statutory accounting. An owner decision must open that before step D.

## 6. The order of work

| # | Slice | The member can then | Waits for |
|---|---|---|---|
| 1 | OI-6a, task 7092 (in build) | Save the company details once | Nothing |
| 2 | 10g, task 7089 | Make a quote with sections, two addresses, GST and an expiry date | 1 |
| 3 | ODO-1, task 7205 | See the Odoo quotes, orders and invoices of a customer in Metorite | The Custom plan |
| 4 | 10m, task 7203 | Turn a won quote into an order, and print a pro-forma | 2 |
| 5 | 10n, task 7204 | Make a GST invoice, with an advance | 4 |
| 6 | 10h, task 7090 | Send a quote and get a signature | 2, and the owner |
| 7 | ODO-2, task 7206 | Send a finished invoice to the accounts in Odoo | 3 and 5 |
| 8 | ODO-3, task 7207, the switch | Stop making quotes and invoices in Odoo | 7, the side-by-side test, and the owner |
| 9 | 10j, 10k and 10l, tasks 7200 to 7202 | Use templates, price lists and variants | 2 |

Slices 2 and 3 share no file, so they can run at the same time.
A slice of row 9 moves in front of the switch if Fracktal uses that feature in Odoo each week.

## 7. Open questions

1. Is the yearly turnover above INR 5 crore? Then each B2B invoice needs an e-invoice number (IRN) from the government portal. `operations_apps.md` §9.5 keeps that off, and the switch waits for it.
2. Does Fracktal have the Odoo Custom plan, and is `odoo-test` the live database?
3. Which number series do the first Metorite invoices use? A clean day for the switch is the start of a financial year, 1 April 2027. The accountant confirms the series.

## 8. Sources and limits

- **Docs:** the Odoo 19.0 and 20.0 pages under `https://www.odoo.com/documentation/20.0/applications/sales/sales.html`.
- **Code:** `https://github.com/odoo/odoo`, modules `sale`, `sale_management`, `sale_pdf_quote_builder`, `sale_margin`, `sale_loyalty` and `l10n_in_sale`.
- **API:** `https://www.odoo.com/documentation/19.0/developer/reference/external_api.html`.
- **End of XML-RPC:** `https://www.odoo.com/documentation/20.0/developer/reference/external_rpc_api.html`.
- **MCP:** `https://www.odoo.com/documentation/20.0/applications/productivity/ai/mcp_server.html`.
- **Plan and speed:** `https://www.odoo.com/pricing-plan` and `https://www.odoo.com/acceptable-use`.
- **Read in less detail:** Subscriptions, Rental, the marketplace connectors, returns and e-wallet.
- **Not tested:** the JSON-2 API against a real Odoo, and the download of an Odoo quote PDF.
- **Not found:** a page that states a hard number for the call limit.
