# Organization Identity — the customer's own mark inside the product

**Status: ◐ PARTIAL, 2026-12-29. OI-6a (company details, task 7092) is merged
(PR 5401, `655e992724`). It is dark behind `ORG_DOCUMENT_DETAILS_ORGS`.
Of OI-6b, each slice but the picture column of a quote is built, dark (§4a). The table of §1 holds the state of each other item. The logo parts were last checked against the code on 2026-08-14.**

> **This spec was written AFTER OI-1 was built, which is backwards and is
> recorded as such.** The owner asked for the logo upload mid-session; it was
> built, and two independent passes (verify + adversarial review) both flagged
> that no ACTIVE spec owned it — so the verifier had no acceptance contract and
> had to check the implementer's own claims, which is the one thing that role
> exists to avoid. This document exists to close that gap and to give OI-2…OI-5
> a contract *before* they are dispatched. Its §4 acceptance criteria were
> written from the shipped behaviour and are therefore weaker evidence than
> criteria written first; treat OI-1's row as "needs re-verification against
> this spec", not as verified.

---

## 1. Scope

A tenant is a company, and a company has an identity: a mark, a name, and
eventually a domain and a letterhead. **Organization Identity is where that
lives.** It is one surface (Settings → Organization), admin-gated, tenant-owned.

| # | Item | Gate | State |
|---|---|---|---|
| **OI-1** | **Logo upload + the shell lockup.** Admin uploads a raster logo. It replaces our mark top-left in every member's shell. Since 2026-10-11 no words of ours sit beside it. Our comet signs the right end of the shell bar (owner decision, `navigation_shell.md` §3.1). | 🟢 AGENT-SAFE | ◐ built, unmerged |
| **OI-1b** | **The logo editor and dark mode.** Any image opens in an editor that trims and crops it and draws the stored PNG. One logo covers both colour modes. | 🟢 AGENT-SAFE | ✅ built 2026-10-09 |
| **OI-2** | **Tenant-scope the store.** `org_settings` must carry `organization_id`, widen its PK, and bind through the seam before a second customer shares a database. | 🟢 AGENT-SAFE | ✅ built 2026-10-09, migration 234 |
| **OI-3a** | **No network wait.** The customer's mark renders from a local cache, revalidated behind it. | 🟢 AGENT-SAFE | ✅ built 2026-08-14 |
| **OI-3b** | **True SSR branding.** The server-rendered HTML itself carries the mark. | 🟢 AGENT-SAFE | 🔴 |
| **OI-4** | **Organization display name** — shown beside/instead of the logo, in the operator console, and on invoices (D38). | 🟢 AGENT-SAFE | 🟡 The tenant rename is built (#1035, 2026-10-15). The operator rename and the cross-plane name sync are built on branch `org-rename` (2026-10-27), not merged. `customer_console.md` CP-8 "Rename an organization" holds the contract. The invoice name waits for SC-5. |
| **OI-5** | **Logo on billing documents** — the customer's mark on their own tax invoice. | 🔴 depends on D38's invoice renderer | 🔴 |
| **OI-6a** | **Company details for documents: the form** (task 7092, D280). The company, the premises, the bank and the usual terms that a quote prints. The contract is §4a. | 🟢 AGENT-SAFE, HIGH | ◐ merged 2026-12-29 (PR 5401, `655e992724`), dark |
| **OI-6b** | **Company details for documents: the format** (D280). The layouts and columns, the number series and the tax settings. The contract is §4a. | 🟢 AGENT-SAFE, HIGH | ◐ built, dark |

### Non-goals

- **Not a theme.** A customer picks a *theme* in Settings → Appearance, from
  our four. They do not get a custom palette, a custom font, or CSS. The
  theming engine is one product themed centrally (owner directive 2026-08-10);
  a per-tenant palette is the exact thing that directive forbids.
- **Not white-labelling.** Our comet at the right end of the shell bar is not
  removable (owner, 2026-10-11). It replaced the "Powered by Metorite" caption.
  If a reseller SKU is ever sold, that is a commercial decision (a D-number),
  not a settings toggle.
- **Not vector art.** SVG is refused — see §3.
- **Not per-Center or per-user branding.** One mark per organization.

---

## 2. Where it lives, and the defect that placement carries

Logo bytes are stored in the **tenant** plane, in `org_settings` (key
`branding`), not in the Control Plane and not in object storage.

**The reasoning:** a logo is a single small org-wide document, read on every
page load, written twice in a company's life. That is the `org_settings` shape.
An object store would mean a bucket per tenant, a signing path, a lifecycle
policy and a second place tenant data can be left behind at deletion — for one
row. The Control Plane is the wrong plane: it holds *commercial* facts about a
customer (seats, credits, placement), not the customer's own content.

> ### ⚠️ OI-2 — `org_settings` is NOT tenant-scoped, and this row will collide
>
> An earlier version of this argument claimed tenancy came free because
> `org_settings` sat behind RLS like everything else. **That was false**, and it
> was load-bearing. The facts, each re-derived from the tree on 2026-08-14:
>
> - `infra/postgres/151_org_settings.sql:33` — PK is `key TEXT PRIMARY KEY`,
>   and its own comment says *"there is no per-tenant key namespace because
>   this deployment is one organisation."*
> - `tests/unit/test_tenancy_boundary.py:191` — `org_settings` is in
>   `BASELINE_UNSCOPED`, one of the 114 tables with no tenant key today.
> - `packages/acb_common/acb_common/org_settings.py:58,81` — a raw
>   `psycopg.connect()` binding no `app.tenant_id`, allow-listed in
>   `tests/unit/test_psycopg_seam.py:63` as *"a binding site the RLS work must
>   convert, not a permanent exemption."*
> - `infra/postgres/generated/03_constraints.sql:998-1008` adds
>   `organization_id` + FK + index but **never widens the PK**.
>
> **Two failure modes.** Before MT-1b promotion: tenant B's upload overwrites
> the one global `branding` row and tenant A's members render tenant B's logo.
> After promotion: the unbound connection reads zero rows under FORCE RLS, so
> every org's logo silently vanishes, and the write raises.
>
> **This is inherited, not introduced** — the `appearance` neighbour has the
> same shape. But branding is the first *content* placed in this table rather
> than a preference, and it is the most visible cross-tenant artifact the
> product has. **OI-2 is a hard prerequisite for customer #2**, not for
> customer #1 (CP-0: today the product can onboard exactly one customer, us).

---

## 2a. OI-1b and OI-2 — what changed on 2026-10-09, and why

**The owner reported that uploads "always" failed.** Two causes, both real.

1. **The save itself crashed.** Two `PUT /settings/branding` answered 500 on
   2026-10-08 with `invalid input syntax for type uuid: ""`. The generated
   tenancy phases had put `org_settings` under FORCED row-level security.
   `acb_common/org_settings.py` wrote through a raw connection that bound no
   tenant. Every read came back empty too. **OI-2 fixes it.** The module binds
   the request's tenant (`set_config(..., true)`) and names `organization_id`
   in both statements. Migration 234 re-keys the table to
   `(organization_id, key)`. Fence: `tests/unit/test_org_settings_tenancy_r8.py`
   (R8, as the non-privileged role, two organizations).
2. **The rules met the person.** A file was refused for its size, its
   shape or its format before the save was even tried. **OI-1b moves that work
   into the uploader's browser.** `LogoEditor.tsx` opens PNG, JPEG, WebP, GIF
   or SVG of any size up to 20 MB. It finds the logo's edges, removes a solid
   background, and lets the admin adjust the crop. Then `logoCanvas.ts` draws
   a PNG 84px tall (3x the 28px slot) and pads its shape to fit 1:2 to 8:1. A
   person no longer meets the server's bounds. The server still checks every
   one.

**Dark mode, from one upload.** `logoImage.ts` finds the share of the logo's
ink that is too dark for the dark sidebar (under 3:1). It then suggests one of
three styles, and the admin can change it:

| Style | When it is suggested | What dark mode shows |
|---|---|---|
| As it is | Under 15% of the ink is too dark | The logo |
| White version | The dark ink is black or grey | `logoDark`: every dark, neutral pixel turned white, colours kept |
| On a light card | The dark ink is itself a colour (navy, maroon) | The logo, on a small white card |
| My dark version | Never: only the admin knows the file exists | `logoDark`: the organization's own dark-background logo, trimmed, its solid background removed |

The logo for a light background is always required. The dark version is
optional (owner direction, 2026-10-09). "Change dark mode" on the Branding
tab reopens the saved logo, so an admin can add a dark version later. It
sends the saved logo back unchanged, so the trim and the background removal
never run on it twice (`savePayload`, fence `logoEditor.test.ts`). The style
`own` passes the same server checks as `white`, and both need their image.

⚠️ The advice is NOT an average of the whole logo. A bright orange mark lifted
the average while navy text beside it vanished (measured 2026-10-09).

The branding row stores `logo`, `logoDark` (white and own styles only) and
`darkStyle`. The server refuses a pair that disagrees. `BrandMark` renders
both images, and CSS shows one per colour mode (`.light` on the root), so a
mode switch waits on no fetch. Fence:
`src/components/orgBrandLockup.mode.test.ts` ties the `.light` class to
next-themes and to BrandMark. The logo shows at the top of the desktop
sidebar and at the top of the phone menu.

## 3. The format rules, and why each one

Authority is the gateway. The frontend copy in `src/lib/orgBranding.ts` is
**advisory** — immediate feedback on an obviously-wrong file — and says so.
Since OI-1b the editor makes every file fit these rules before it is sent.

| Rule | Value | Why |
|---|---|---|
| Formats | PNG, JPEG, WebP | Raster only. |
| **SVG** | **refused by the server, opened by the editor** | An SVG is a document that can carry script and external references, so the STORED file must never be one. Since OI-1b the uploader's browser draws an SVG as a PNG through an `<img>`, where it runs no script, and only the PNG is sent. The server still refuses SVG bytes. |
| Max bytes | 128 KiB raw | Keeps the row a row rather than a file in a column — which is what §2's placement argument depends on. Also bounds what every member downloads on load. |
| Edge | 32–2048 px, longer side | Below is a favicon; above is a print asset. |
| Aspect | 0.5–8.0 (w/h) | Size alone does not stop a 1:20 sliver that renders as a 2px smear. |
| Type detection | **magic bytes only** | The declared content type is caller-controlled. The stored `data:` URI is *rebuilt* from the sniffed type — an echoed URI is a stored-XSS sink wearing an image's clothes. |

Header parsing is `packages/acb_common/acb_common/image_probe.py`: fixed offsets
and length-prefixed chunk walks, **no pixel decoding**, no dependency. The
trade is explicit — we verify the header, not the body, so a corrupt payload
renders broken in the browser rather than running a decoder over hostile input
on the server.

---

## 4. Acceptance

> ⚠️ Written from shipped behaviour (see the banner). OI-1 needs
> re-verification against these, not credit for having produced them.

**OI-1 — done when:**
1. An admin uploads a PNG/JPEG/WebP at `/settings/organization`; it renders
   top-left in the desktop sidebar and the mobile menu, above the attribution.
2. An org with no logo renders our own mark and a fallback caption —
   deliberately, not as an empty box.
3. A file whose declared type disagrees with its bytes is judged on the bytes,
   and the stored URI carries the sniffed type.
4. Every bound in §3 rejects with a message naming the actual problem.
5. `GET` is readable by any member; `PUT`/`DELETE` require
   `admin:settings:manage`, **asserted by a test that reads the route's
   dependency closure** (the idiom is `test_settings_appearance.py::_required_permissions`).
6. The settings preview renders the shell's own component, in a box width-matched
   to the rail — not a copy, and not in a roomier box.

**OI-2 — done when:** `org_settings` carries `organization_id`, its PK is
`(organization_id, key)`, the write path binds the tenant through the seam,
`test_tenancy_boundary.py` no longer lists it in `BASELINE_UNSCOPED`, and a
**two-org live-Postgres test** proves org A cannot read or overwrite org B's
branding row (R8 — a hermetic fake cannot show this).

**OI-3a — done when:** a returning member's logo paints without waiting for
`/api/settings/branding`. ✅ **Measured 2026-08-14** in Chromium with the
endpoint deliberately held at 3 s: the cold visit correctly waits (nothing
cached yet), the warm reload paints in **582 ms** — dev hydration cost, not the
network — and the cache survives the outage path rather than blanking the
customer's brand.

The cached value is read back through `isRenderableLogoUri`, because
**`localStorage` is not a trust boundary**: anything that has ever run on this
origin can write that key, and it becomes an `<img src>`. A cache hit is
validated exactly like a network body.

**OI-3b — done when:** the server-rendered HTML for a member of an org with a
logo contains that logo and not the fallback caption.

> ⚠️ **OI-3a does NOT achieve this, and the split is the honest record of that.**
> The original single criterion said "SSR HTML contains the logo". What shipped
> removes the network round-trip and leaves a one-frame swap at hydration.
> Closing OI-3b means the root layout fetching branding server-side and
> threading it into the shell — bigger than it sounds, because both shells are
> client components. The theme engine's answer (`STORAGE_KEYS.orgTheme` plus a
> pre-paint `boot.ts`) works for CSS variables and does not transfer to an
> `<img>` that React owns.

---

## 4a. OI-6 — the company details for documents

**Objective.** One form in Settings, Organization holds each detail that a quote or a proposal prints. The store is `org_settings`, under the key `document_details`. There is no new table.

### OI-6a: the form (merged, dark)

| Group | Fields |
|---|---|
| Company | Legal name, trade name, GSTIN, PAN, registered address, phone, email, website |
| Premises | One row for each: name, address, state, GSTIN |
| Payment | Bank name, account, IFSC, UPI, payment terms |
| Usual terms | Validity, currency, warranty, delivery terms, name of the signatory |

**Done when:**
1. The form keeps two premises apart, each with its own address, state and GSTIN.
2. Two organizations never read each other's details (R8, live Postgres).
3. Only a holder of `admin:settings:manage` reads or changes the form. For an organization off the flag, the route answers 404 and no tab draws.
4. A wrong GSTIN, PAN or IFSC gives a message beside its field, and nothing saves.
5. A save over the newer save of another admin is refused. The first admin then picks which version stays. The own save of the page, after a lost answer, is not refused.
6. A read fault never draws an empty form.
7. A reload, a close of the page or a click on a link asks before typed text goes away. Remove, "Discard changes" and "Use their version" each offer Undo, on this tab only. Limit: the Back button of the browser does not ask, because the shared `useLeaveGuard` does not guard it.
8. A save with no clear answer says that it may have landed. "Discard changes" then reads the details again, and it shows what that read gives. Limit: a save that is still on its way can land after that read.
9. No log line and no audit line holds a value.
10. The reduced copy of production holds no company details (`infra/staging/minimise.sql`).
11. A switch of the account and a sign-out ask first when a form that uses `useLeaveGuard` holds unsaved text (`lib/accountQuestion.ts`). "Stay" sends nothing. The forms that use the guard have only this one way. The quote form of a deal is one of them (`crm_complete.md`, "The way out"). A form that does not use `useLeaveGuard` is not part of this criterion.
12. The first read fills the form only with the details of the organization that the page shows. When the page shows another one later, the form keeps its own organization, and its save is refused. A save names the organization that the form was read from. The gateway answers 409 when the session is in another one, or when the save names none. The typed text stays on the page. Limit: a page that hears a change of the account in another tab saves again only after a reload.

**Flag:** `ORG_DOCUMENT_DETAILS_ORGS`, default empty. The owner preview gates the flip.

**Fences:** `test_org_document_details.py`, `test_org_document_details_r8.py`, `test_staging_minimise_r8.py`, `documentDetails.test.ts` and `accountQuestion.test.ts`.

**For a new quote (CRX 10g-2).** `usual_validity_days` gives the number of days alone, so the server can fill the day that a quote ends. It never raises.

**For the quote.** `printable_details` gives the details to a PDF route in the same process. No route gives them to a member who is not an admin. A quote that prints the right address and GSTIN of each premises is the work of `crm_complete.md` 10g.

### OI-6b: the format (all but the picture column is built, dark)

| Group | Fields |
|---|---|
| Format | One of three fixed layouts, and the columns: HSN, unit, discount, picture |
| Numbers | The number series of the quotes |
| Tax | The tax settings |

**Done when:** an admin picks a layout, the columns, the number series and the tax settings, and a quote prints with them. OI-6b uses the store, the right and the flag of OI-6a. There is no template designer.

| Slice | Task | What it gives | State |
|---|---|---|---|
| OI-6b-1 | 7492 | The columns HSN, unit and discount, on or off | ◐ built 2027-01-01 on branch `quote-format-424d7fbf`, dark |
| OI-6b-2 | 7494 | One of three fixed layouts | ◐ built 2027-01-01 on branch `quote-layouts-b2af370c`, dark |
| OI-6b-3 | 7495 | The number series (migration 936) | ◐ built 2027-01-01 on branch `quote-number-e7d667a7`, dark |
| OI-6b-4 | 7493 | The GSTIN that sells, GST on, and the place of supply. It blocks 10g-6b | ◐ built 2027-01-01 on branch `quote-seller-0a3acd8d`, dark |
| OI-6b-5a | 7496 | A product has one picture: add, replace and remove | ◐ built 2027-01-01 on branch `quote-picture-87503887`, dark |
| OI-6b-5b | 7544 | The picture column of a quote. It needs OI-6b-5a | ◐ built 2027-01-01 on branch `quote-picture-87503887`, dark |

**OI-6b-1, as built.** The group `format` holds `hsn_sac`, `unit` and `discount`, each `show` or `hide`. The card "Look of a quote" has one switch for each.
1. A column that is off has no head and no value in the PDF, and the product name takes its room. With each column on, the page is as before.
2. The discount column still prints on a quote that has a discounted line. Without it, the amounts do not add up.
3. The row holds `format` only while a column is off or the layout is not `standard`. An older process refuses a group that it does not know, so a rollback then reads each other row. After a rollback, an organization with such a row gets 503 on the form and on each PDF. The repair is to roll forward, or to remove `format` from that row. A rollback of the gateway alone also closes the form in the new web app. No case loses data. Until the repair, a new quote of that organization gets no "valid until" day.
4. A save with no `format` group is 422, so an old tab never turns a column back on.
5. Limit: a second download of an old quote has the columns of today. Its lines and sums do not change. The quote on the deal screen shows each column.

**Fences of OI-6b-1:** `test_org_document_details.py`, `test_crm_quote_document.py`, `test_crm_quote_pdf_r8.py`, `documentDetails.test.ts` and `companyDetailsTab.live.test.tsx`.

**OI-6b-2, as built.** The field `format.layout` holds one of three names. The card "Look of a quote" has one pick for it, above the switches of the columns.

| Layout | Text | Room between the parts, about | Logo, at most | For |
|---|---|---|---|---|
| `standard` | 8.5 points | As before | 200 x 52 points | Each quote, until an admin picks another one |
| `compact` | 7.5 points | 40% | 150 x 36 points | A long quote. A quote of 100 lines takes three pages and not four |
| `spacious` | 9.5 points | 180% | 260 x 84 points | A short quote that a customer reads on paper |

1. Each layout prints the same words in the same order. One renderer draws all three, and `QUOTE_LOOKS` of `pdf_render.py` holds the sizes. The standard page is the page of before, to the point.
2. A layout changes sizes only. The DRAFT mark, the head of the table and the page number are on each page in each layout.
3. With wide numbers, the table takes a smaller text. The smallest one is the same in each layout, so no layout refuses a quote that Standard prints. Limit: a quote of almost 300 pages can pass the page limit in Spacious.
4. An unknown layout is 422 at the form, and the renderer refuses it too.
5. The row holds `layout` only when it is not `standard`. A rollback has the effect and the repair of OI-6b-1, point 3. A save with no `layout` is 422.
6. Limit: a second download of an old quote has the layout of today. Its lines, sums and number do not change.
7. A title of the terms or of the bank stays on the page of its text (task 7537). A text of more than half a page still breaks.

**Default that the owner can change.** The names and the sizes of the three layouts. The owner sees captures of all three before the flip.

**Fences of OI-6b-2:** the same files as OI-6b-1.

**OI-6b-3, as built.** The group `numbers` holds `prefix` and `start`, both text. The card "Number of a quote" has a field for each.
1. All quotes of one deal share one number, and each has its version: "KM-0142, version 2". The number has four digits or more.
2. The number comes at the first download, in a short transaction before the page is laid out. So a failed page and a second try use one number. A refused download takes none. A number with no page can stay as a gap.
3. `crm_quote_numbers` has one row for each numbered deal, and the highest `seq` is the counter. ⚠️ No code deletes a row. So a start over, a deal that goes for good and a lower first number never give a number again. Only the purge of the organization removes them.
4. The row holds the number with the prefix of its day. A new prefix changes no old quote.
5. A prefix has at most 10 letters, digits, "-" and "/", and it never ends with a digit. Else "A1" with "0002" reads as "A" with "10002".
6. The page prints the number in its facts and in the head of each later page. The file name, the deal screen, the chat list and `quotes.csv` show it too. In the file name, a "/" is a "-".
7. Takers of one organization wait in turn for one lock. That lock is on no quote, so a save never waits for it and `updated_at` stays.
8. The stored row holds `numbers` only when it is not the usual one. A rollback has the effect and the repair of OI-6b-1, point 3. A save with no `numbers` is 422.
9. Limit: a first number that is too high cannot go back after a download used it.
10. The number never breaks over two lines, because a cut number reads as another one. A wide number gets more room.

**Defaults that the owner can change.** One number for each deal. No prefix, start at 1, four digits, and no new start in April.

**Fences of OI-6b-3:** `test_crm_quote_numbers_r8.py` (R8), `test_org_document_details.py`, `test_crm_quote_document.py`, `recordQuotes.live.test.tsx` and `companyDetailsTab.live.test.tsx`.

**OI-6b-4, as built.** The group `tax` holds `mode` (`none` or `gst`) and `seller_gstin`. The card "Tax" has a switch, and then the pick of the GSTIN that sells.
1. With GST on, the GSTIN that sells must be the one of the company or of one premises, and that place must have an address. Else the save is 422 at that field. So nobody removes the premises that sells by mistake. A stored row that breaks this rule gives no PDF (503), and the form still opens.
2. The page prints the address and the GSTIN that sell. Two places of one state share a GSTIN. Then the first place with an address prints: the company, or the premises in the order of the form. The form names that place. The state of a premises prints too.
3. The page prints the place of supply (IGST Act, section 10(1)). Goods that go to the buyer are supplied at the delivery state. Goods that go to another person for the buyer are supplied at the invoice state, and two different GSTINs show two persons. For goods with an invoice address alone, it is the state of that address. In each other case the page prints no line. `quote_tax.place_of_supply` holds the rule since 10g-6b, and `crm_complete.md` §16, "The tax rule", lists those cases. An accountant can check this rule.
4. This slice puts no tax sum on the page. 10g-6d of `crm_complete.md` §16 puts it there.
5. With GST off, the page is as before, and the store keeps no seller. Limit: a second download of an old quote has the seller of today. So 10g-6 keeps the state of the seller, the place of supply and the rates on the quote. It never keeps the GSTIN of the seller.
6. The row holds `tax` only while GST is on. A rollback has the effect and the repair of OI-6b-1, point 3.

**Defaults that the owner can change.** The prices are before tax. One GSTIN sells for all quotes. A seller with no GST leaves the switch off.

**Fences of OI-6b-4:** the same files as OI-6b-1.

**OI-6b-5a, as built.** The Products tab has the card "Picture of …" while `CRM_QUOTES_ORGS` is on. The routes are `PUT`, `GET` and `DELETE /crm/products/{id}/picture`.
1. The body, the turns and the confined child are those of the pictures of a landing page (`form_pictures.py`). The upload is a PNG or a JPEG of at most 5 MB. What the child writes is at most 256 pixels long and 32 KiB, with no EXIF and no GPS. The upload itself is never stored.
2. A product has one picture. The last write wins, and the old file goes in the same transaction.
3. The row is in `studio_record_files`, with the field key `picture`. It is no field of the object `product`, so no form and no record write reaches it. The delete of the product takes it.
4. The bytes count against the 5 GB of the organization. An organization at that limit gets 429 `storage_quota_exhausted`, but a smaller picture still replaces a larger one.
5. D108 sends files to object storage. A small picture that our own child wrote may stay in Postgres, as the pictures of a form do (migration 702).
6. Each member who can set the GST rate can set the picture. A Mirror organization gets 409, because Zoho owns its products.
7. `GET /crm/products` names the picture of each row and gives no bytes. With the flag off, the answer is as before.
8. Limits: no chat tool, no history of the changes, and no picture in the ZIP of all records.

**Fences of OI-6b-5a:** `test_crm_product_pictures.py`, `test_crm_product_r8.py` and `productPicture.live.test.tsx`.

**OI-6b-5b, as built.** "Look of a quote" has the switch "Picture column". It is off until an admin turns it on.
1. **The store.** `format.picture` is `hide` or `show`. The row holds the field only while it is `show`, so an older process reads each other row after a rollback. A rollback with the switch on has the effect and the repair of OI-6b-1, point 3. A save with no `picture` key is 422.
2. **Off is as before.** With the switch off, or with no picture on any line, the page has no such column. Each word then has the place that it had before. A line without a picture has an empty cell.
3. **Whose pictures.** `quotes.py` reads the picture of each product of the quote in one statement, in the session of the organization that reads the quote. The renderer takes bytes only, and never a path or a link.
4. **A failed read** is 503 `pictures_unread`, before the layout. Nothing is frozen and no file goes out. A page with no picture would say that the product has none.
5. **The room.** A picture is at most 40 points on each side, and it keeps its shape. The name needs 100 points beside it. The column goes away when the name has less in the smallest text of the table. The quote then prints without the pictures.
6. **The size.** Ten lines of one product hold one image object. A PNG with clear parts becomes a JPEG on white, because MuPDF packs its pixels badly. That JPEG is at most 64 KiB, so a picture of pure noise loses some quality. 100 lines with 100 pictures of noise took less than 8 seconds and stayed under 8 MB in each layout (2027-01-01, `aroh-dev-1`). The limits are 13 seconds and 10 MB.
7. **Limits.** An old quote shows the picture of today, and none after the delete of the product. No chat tool turns the column on, and the quote on the deal screen shows no picture.

**Fences of OI-6b-5b:** the same files as OI-6b-1.

### The draft of Mira (task 7093)

`company_context.md` CON-6 owns the draft. A member uploads an old quotation in the chat. Mira shows each value that she found, with its file and page. Nothing saves before an admin confirms it. The customer of that quotation, and its prices, never enter the form.

---

## 5. Current file paths *(re-verify at dispatch — R4/§1.4)*

| Path | Role |
|---|---|
| `packages/acb_common/acb_common/image_probe.py` | header-only format + dimension probe |
| `apps/services/gateway/gateway/routes/settings.py` (`_BRANDING_KEY` onward) | `GET`/`PUT`/`DELETE /settings/branding` |
| `packages/acb_common/acb_common/org_settings.py` | the store — **the OI-2 conversion site** |
| `infra/postgres/151_org_settings.sql` | the table |
| `workbench/control_plane/src/lib/orgBranding.ts` | advisory pre-check, lockup decision, aspect maths |
| `workbench/control_plane/src/components/OrgBrandLockup.tsx` | `BrandMark` (presentational) + the linked lockup; one lockup for both shells |
| `workbench/control_plane/src/app/settings/organization/page.tsx` | the surface |
| `workbench/control_plane/src/app/api/settings/branding/route.ts` | BFF |
| `tests/unit/test_settings_branding.py` | probe + route tests |
| `workbench/control_plane/e2e/org-branding.spec.ts` | ⚠️ theme + lockup e2e — authored, **unverified**, see §7 |
| `apps/services/gateway/gateway/document_details.py` | OI-6a: the one store of the company details, the rule of each field, the flag |
| `apps/services/gateway/gateway/routes/document_details.py` | OI-6a: `GET` and `PUT /settings/document-details` |
| `workbench/control_plane/src/app/api/settings/document-details/route.ts` | OI-6a: BFF |
| `workbench/control_plane/src/app/settings/organization/lib/documentDetails.ts` | OI-6a: the store of the form. `useDocumentDetails.ts` beside it holds the store for the page |
| `workbench/control_plane/src/app/settings/organization/CompanyDetailsTab.tsx` | OI-6a: the tab |
| `tests/fixtures/document_details_clean_cases.json` | OI-6a: how the gateway cleans a value, for both test runners |
| `infra/staging/minimise.sql` | OI-6a: the delete of the key from the reduced copy |

---

## 6. Verification commands

```bash
uv run pytest tests/unit/test_settings_branding.py -q
uv run ruff check . --select F821,F601,F602,F502,F7,B006      # the blocking CI gate

cd workbench/control_plane
npx tsc --noEmit
npx vitest run src/lib/orgBranding.test.ts
npx vitest run src/lib/theme/                                  # 8 conformance rules

# The theme + lockup pass (§7 — currently CANNOT BOOT, see the warning there).
npm run test:e2e -- e2e/org-branding.spec.ts
```

For OI-6a, start the scratch databases first (`scripts/dev_db.sh`). A skip of an R8 file is not a pass.

```bash
uv run pytest -q tests/unit/test_org_document_details.py tests/unit/test_staging_export.py
uv run pytest -q tests/unit/test_org_document_details_r8.py tests/unit/test_staging_minimise_r8.py

cd workbench/control_plane
npx vitest run src/app/settings/organization src/app/api/settings/document-details
```

---

## 7. Gate labels and standing warnings

- **OI-1, OI-3, OI-4 — 🟢 AGENT-SAFE.**
- **OI-2 — 🔴 BLOCKED**, not owner-gated: it is dispatchable the moment MT-1b's
  promotion lands, and not before.
- **OI-5 — 🔴** until D38's invoice renderer exists.
- **OI-6a and OI-6b — 🟢 AGENT-SAFE, tier HIGH.** They hold a bank account. The flip of `ORG_DOCUMENT_DETAILS_ORGS` is gate `enforcement-flip`, after the owner preview.
- ⚠️ **Never return the company details from a route for a member who is not an admin.** Never log a value of them.

> ### ⚠️ The e2e suite cannot boot in a container without auth config — and CP-0 is why
>
> The two standalone theme scripts were folded into `e2e/org-branding.spec.ts`
> on 2026-08-14, which removes the second Playwright seam and the hardcoded
> POSIX browser path. **The spec has not been run.** `playwright.config.ts`
> serves the suite with `next start`, i.e. `NODE_ENV=production`, and
> `authPosture` grants its dev bypass only when `NODE_ENV !== "production"`. So
> with no auth environment the proxy answers `/chat` with **503**, the
> `webServer` readiness probe never goes green, and *every* spec in `e2e/`
> times out before a single test runs — measured, not inferred.
>
> **This is a consequence of CP-0 (`8f6eb79`, "auth fails closed").** Before it,
> auth failed OPEN when unconfigured, so a production build with no auth env
> served pages and the suite booted. Failing closed is correct and stays; the
> defect is that it silently took the e2e suite with it and **nothing noticed,
> because nothing runs `e2e/` in CI.** That is the same shape as CP-3's
> R8 fences skipping while reporting green.
>
> **UPDATE, same day — the readiness half is FIXED; a second defect is not.**
> `playwright.config.ts` now serves the suite with `next dev`, which uses the
> bypass `authPosture` already defines (`NODE_ENV !== "production"`) rather than
> inventing one — so the suite boots. Escalating that to an owner decision was
> wrong; it was a config choice. **The trade is real and stated in the config:**
> these specs now exercise the dev bundle, so production-only faults
> (minification, RSC boundaries) are uncovered.
>
> But the app **does not hydrate** under the dev server in Playwright: zero
> `/api/**` requests are issued, the console repeats a failed
> `_next/webpack-hmr` WebSocket handshake, and the shell sits on its
> server-rendered fallback. So `e2e/org-branding.spec.ts` is marked
> `test.fixme` in full.
>
> ⚠️ **The partial pass was the dangerous part.** Before the marking, 9 of 18
> tests passed — every one a fallback or outage case, i.e. exactly what an
> un-hydrated page already renders. They would pass with the client bundle
> deleted. A green half of a suite that cannot execute its subject is worse
> than a red one.
>
> Owed, and NOT decided here: the runner needs a deliberate test-auth posture.
> Inventing a bypass environment variable is a security decision with an owner,
> not a detail an implementer picks — so it is written down rather than done.
> Until then `e2e/org-branding.spec.ts` is **authored but unverified**, and must
> not be counted as passing.

> ⚠️ **The theme harness is ADVISORY and must not be described as
> coverage.** Nothing runs it in CI; putting a browser in the PR job is an
> owner decision. It also has two open defects of its own, recorded here rather
> than in a commit message nobody re-reads: it is a **second Playwright seam**
> beside `e2e/` + `playwright.config.ts` + `scripts/run-e2e.mjs` (CLAUDE.md §4:
> extend the shared seam, never add a parallel one), and it hardcodes a POSIX
> browser path that breaks the Windows primary dev box — which is the exact
> reason `run-e2e.mjs` resolves the browser instead. Folding it into `e2e/` is
> owed.
>
> Its own history is the argument for R7: the first version's `clipped`
> assertion **could not fail in the case it was written for** (it matched the
> outer flex container, which is never truncated) and was reported as a working
> fence. It is honest now only because a mutation test was run against it.
