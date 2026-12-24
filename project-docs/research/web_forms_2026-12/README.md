# Web forms and landing pages, 2026-12

This folder is a research record (see `../README.md`). It owns no work and no
status. `specs/crm_conversational.md` CRM-M10 owns the work. Metorite holds
the state, under epic task 4933 (D118). This page is the intent page of web
forms (D265).

## What it holds

| File | What it holds |
|---|---|
| `index.html` | The experience, as a story with drawings. It holds the destinations, the screens, the design options, the ways to embed, the uses, the edits and the build order. Open it in a browser. |
| `today-builder.png` | The form builder on production, 2026-12-10. It shows no customer data. |
| `today-visitor.png` | The public form page of today, drawn from `form_page.py` with example fields. |

## What the owner asked (2026-12-10, in chat)

1. How do we make a form, and embed it in an existing website?
2. Can we make a full form and a landing page? How does a person design them?
3. A new module must show up as a destination. A form must feed one pipeline
   of many, by product or by event.
4. Think of each user story: how forms are used, edited, designed and embedded.
5. All of it must work from the chat too, as the AI Studio does.

## The evidence

Each row was read at `e8be43844e` or measured on production on 2026-12-10.

| Claim | Evidence |
|---|---|
| The public address is off | `https://forms.metorite.com/f/embed.js` gives no HTTP answer. PR 3739 adds the site, and it waits for one owner line |
| Visitors read the form name | `form_page.py` `render_form` draws it as the `<h1>`. `FormEditor.tsx` says "Only you see this name" |
| Each form looks the same | `form_page.py` `_STYLE` is one fixed style. No logo, no colour setting, and the button always says "Send" |
| A deal form picks a pipeline and a stage | `FormEditor.tsx`, the card "Where do submissions go?" |
| A lead form has no pipeline picker | `FormIn.lead_pipeline_id` is saved and used. The editor has no control |
| Only Lead and Deal are targets | `routes/crm/form_targets.py` |
| A member cannot make a CRM module | `routes/crm/modules.py` has no create route |
| A live form keeps its first pipeline | `routes/crm/forms.py` `TARGET_KEYS` gives 409 `form_live`. No copy button exists |
| Nobody can set up the thank-you mail | No UI file reads `confirmation_mail`. The chat refuses it and names the editor. Task 5351 is the missing screen |
| The page can show no picture | `form_page.py` `page_csp` is `default-src 'none'` |

## The tasks

| Step on the page | Tasks |
|---|---|
| 0. The link works | 4938 (PR 3739) |
| 1. Our form, in our colours, on our website | 5891, 5892, 5905, 5012, 5015, 5016, 5351, 5567, 5568. Demo: 5893 |
| 2. Any pipeline, any module | 5894, 5895, 5896, 5897, on 2042, 2045, 2734 and 5010. Demo: 5898 |
| 3. Made in two minutes | 5899 and 5906, on 5013 and 5671 |
| 4. A landing page by evening | 5900, on 3043 |
| 5. What works | 5901 |
