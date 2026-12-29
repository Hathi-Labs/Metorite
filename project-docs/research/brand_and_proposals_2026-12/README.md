# Your company, in every document, 2026-12

This folder is a research record (see `../README.md`). It owns no work and no
status. Metorite holds the state: task 6034, under the epic WS-CON (task 3039).
The owner approved the recommendations in chat on 2026-12-10: "go with your
recommendations". Each step still starts from a spec row and a task.

`index.html` is the plan page. Open it in a browser.

## What the owner asked for (chat, 2026-12-10)

- "A proposal or quote generator within Metorite itself", without more complexity.
- A knowledge base of the company: products, prices, customers, brochures and old
  quotations. From it, Metorite infers the brand manual. From the manual, it makes
  quotations, proposals, presentations and images.
- "This might not just be part of the CRM, but be part of a system for overall
  Metorite itself." The owner also named a "sales center" as a possible home.

- "An artifact editor, similar to how we have the AI Studio". It is a document
  editor on the left of the chat. It is "a standard way in which any kind of
  documentation can be created by Metorite".
- "Anneal the artifacts and file storage app as well". Documents are then
  "properly filed", and a person can come back to each one and work on it.

## What the owner decided (chat, 2026-12-10)

1. No new app and no Sales Center. This amends D22: quotes stay in the CRM, and
   the brand and the documents are part of the core.
2. The look comes first, then quotes. The owner then asked for the editor and the
   library. So they go in front, and the look is built beside step 1.
3. Anyone who can edit a deal may send a quote. A discount over 10% asks the owner.
4. One editor on the left of the chat, for every kind of document.

Open: where Fracktal keeps its prices, brochures and old quotations. Whether to
keep older versions (`artifact_management.md` §13 Q6, an owner gate). Whether to
rename Artifacts to Documents.

## What changed on 2026-12-29

D280 puts quotes before the library and the editor, for all companies. Old quotations, brochures and prices exist in no system, so members upload them in the chat. `index.html` still shows the order of 10 December. The current order and the slices are in `specs/company_context.md` §16.5.

## The decisions that bind

| Decision | What it says | What the plan does with it |
|---|---|---|
| D22 | The proposal generator is a CRM feature, inside the Sales package | Quotes stay in the CRM. The brand and the documents become part of the core. **This amends D22, so it needs the owner's yes** |
| D49 | Centers leave the surface | No Sales Center. The page asks the owner to confirm |
| D205 point 7 | The CRM catalog owns product and price | Each price comes from the catalog |
| D162 | Files are one library. A deleted chat keeps its files (the owner, 2026-11-02) | Step 1 builds it. Point 2 takes Artifacts off the sidebar. **The plan keeps it there, because the owner now asks for the app. That amends point 2** |
| D216 | Company content: no new store, and a person confirms | The plan reuses CON-1 to CON-5 |
| D238 point 3 | Where a field lives | Price and cost are catalog fields |
| D262, D131 | Mira prepares, and a person approves what leaves | A person sends each quote |
| D263 | A person certifies the cost split | Only named people see a margin |

## What exists today

Two read-only surveys read the code at `6072d72de9` on 2026-12-10. A third check
read the flags of the production server and counts of one organization.

| Part | State | Where |
|---|---|---|
| Deck and report maker | Live, PDF only. It refuses images by design | `acb_skills/documents.py`, `gateway/pdf_render.py` |
| Org logo | Live. The deck maker does not read it | `gateway/routes/settings.py` |
| Product list | Live for each organization. No price, cost, currency or picture | `gateway/routes/crm/products.py` |
| Brand kit, reuse of pictures, pptx (CON-1 to CON-5) | Not built | `company_context.md` §16 |
| File library | Built. Its switch is absent on production, so it is off | `ARTIFACT_REGISTRY_ENABLED` |
| Text search inside a file (AM-7) | Not built | task 206 |
| Script sandbox with python-pptx and python-docx | On for three organizations. No full deck was tried | `MAF_CODING_SCOPE`, `SANDBOX_IMAGE` |
| Record PDF with the logo, and the app logo maker | On for each organization | `STUDIO_DOCUMENTS_ORGS`, `STUDIO_LOGO_ORGS` |
| Quote: lines, number, version, send | Not built. The November tasks 2736 and 2737 are not on the board | `building_blocks.md` §2 |
| Audience `customer-safe` (KS-11) | Not built | task 2725 |
| A fence between two customers of one organization | Does not exist | none |
| Public page for a document, signing, "opened" | Not built. The public door holds forms and mail opt-out only | `gateway/public_door.py` |

Fracktal's organization held no library files, one knowledge page and two products
on 2026-12-10. So step 1 starts with bringing material in.

## The editor and the files today

A third read-only survey read the code at `cb7764276c` on 2026-12-10. The live
Artifacts page was also opened, read only.

- **A side panel exists and production does not use it.** `SidePanelEditor.tsx` and
  `DocumentPane.tsx` mount only in the old chat page. The live dock opens
  `ArtifactViewerModal` over the chat. So step 2 mounts the panel in
  `AssistantDock.tsx`, and does not build a new one.
- **The best base for a page is the Knowledge editor** (TipTap, with markdown as
  the stored body). It is tied to Knowledge today.
- **No made document has an editable source.** `make_document` keeps the PDF only.
  The plan stores one source for each document. The PDF, Word and PowerPoint files
  are copies of it.
- **A file save has no version check.** Studio and web forms (PR 4256) have one, the
  `based_on` and 409 pattern. Step 2 copies it first.
- **Deleting a chat deletes its files** (`routes/chat.py`, `purge_thread_files`).
  D162 point 8 and AM-10 fix it. AM-10 had its audit on 2026-11-02, and it is HIGH.
- **Files live in 13 places.** The registry `artifacts` is the one library of D162.
  It is off, and no screen reads it. The epic is task 188.
- **The slices exist** in `artifact_management.md`: AM-2 the library, AM-3 sharing,
  AM-4 finding, AM-7 the text index, AM-9 older versions, AM-10 the kept files.

## Not checked

- How well the sandbox makes a deck in a company template.
- The AI credits that one document costs.
- How many old quotations sit in sent mail. Mailboxes are private, so nobody counted.
- The vendor claims on the page. They come from search results and vendor pages.
- The Indian tax lines. They need an accountant.

## Sources

- Claude artifacts, read on 2026-12-10: <https://support.claude.com/en/articles/9487310>
- ChatGPT documents, read on 2026-12-10: <https://help.openai.com/en/articles/20001278-creating-and-editing-documents-spreadsheets-and-presentations-with-chatgpt>
- ChatGPT Library, read on 2026-12-10: <https://help.openai.com/en/articles/20001052-library-for-chatgpt-faq>
- The note on ChatGPT canvas, May 2026: <https://zapier.com/blog/chatgpt-canvas/>
- Google Pomelli: <https://blog.google/innovation-and-ai/models-and-research/google-labs/pomelli/>
- Microsoft brand kits: <https://support.microsoft.com/en-us/topic/create-and-manage-official-brand-kits-in-the-microsoft-365-copilot-app-6bc8a5a7-5697-466b-9e1f-302a38d44afc>
- Qwilr: <https://qwilr.com/blog/best-proposal-automation-software/>
- PandaDoc: <https://www.pandadoc.com/blog/proposal-software/>
- Old content as its own fault, apart from invented content: <https://www.inventive.ai/blog-posts/ai-hallucination-in-rfp-responses>
- Quotations in India: <https://tallysolutions.com/business-guides/how-to-write-quotation/>
- Decks that keep to a template: <https://pypi.org/project/pptx-cli/>
