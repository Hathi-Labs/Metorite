# Mail provider fixtures (DIG-4, task 5255)

These files hold documented provider shapes for Outlook, Gmail and IMAP.
`tests/unit/test_mail_provider_fixtures.py` reads them.
The spec is `project-docs/specs/email_app_master_plan.md` §24.9b.
We invented each value in them.

## Allowed sources

Use one of these sources only:

1. A public documentation page of a provider.
2. A shape that the repo already holds.
3. The dev stack. Give it the source `repo`, with a ref to the code that makes it.
4. A DIG-5 canary mailbox.

Never take a fixture from a mailbox of a member. Never take one from production.

## The `_provenance` field

Each file has `_provenance` with two keys:

| Key | Value |
|---|---|
| `source` | `doc`: a public page gives the shape. `repo`: the repo already holds the shape |
| `ref` | One or more refs, with ` ; ` between them. A ref is a page URL or `path:line` |

Keep the value `recorded` for a fixture from a DIG-5 canary mailbox.
The test refuses it today.
The change that adds the first such fixture also widens that check.

## Changes to a documented example

- The delta query page shows `isRead` as a string. The Graph message type is a boolean, so `outlook/delta_page_2.json` holds a boolean.
- `outlook/draft_documented.json` holds `"from": null`. The draft example that it cites shows no `from` value.

## Add a fixture from a canary

1. Get the approval of the owner on the Metorite task.
2. Take the answer from the canary mailbox only.
3. Scrub it with the steps below.
4. Set `source` to `recorded`.

This is the only path that moves a class of `bad_id_form` or `duplicate` to
`file` for Gmail or IMAP. The change needs an edit of the table in §24.2.

## Scrub steps

1. Replace each address with one on `example.com`, `example.org` or a `.test`
   domain. This includes a `Message-ID`.
2. Write new text for each subject, body, snippet and name of a person.
3. Remove each token, cookie and authorization header. Give a paging token a
   value that starts with `fixture-`.
4. Give each id a new value. Keep the documented form of the id only.

## What the sources do not give

- No Gmail page that DIG-4 read states the form of a message id. The hex form
  comes from `tests/unit/fixtures/gmail/`. So these files do not prove the
  Gmail pattern of `bad_id_form`.
- The IMAP files use shapes that the repo already holds. They come from the
  test fakes and from `providers/imap.py`.
- Zoho has no fixture. The repo holds no Zoho IMAP shape. The public IMAP help
  page of Zoho Mail (`https://www.zoho.com/mail/help/imap-access.html`) names
  no IMAP folder.
- The documented Graph drafts have a `receivedDateTime`. The draft with no
  date comes from `tests/unit/test_email_persist_refuse.py`.

## The folder `tests/unit/fixtures/gmail/`

That folder belongs to `tests/unit/test_gmail_parse.py`. DIG-4 does not change it.
