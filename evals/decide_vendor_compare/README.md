# Decide vendor compare

This eval compares two decide vendors, Jev and Google gemini-decision-2. It uses the exact questions that the product asks about email.

## What it proves

It shows which vendor gives the better decision on the two email features that call `acb_llm.decide`:

- `email.rule_match`: does a user rule fit an email.
- `email.thread_status`: whose turn is it in a thread.

It reports accuracy, how often the product would act, and how often it would act wrongly. It also reports Brier score, calibration, latency and the model that answered.

It does not call a model. It does not use the network. The cases are synthetic. No real person or address appears in them.

## Files

- `cases.json`: 62 cases. 33 are `email.rule_match` and 29 are `email.thread_status`. Six are marked `"ambiguous": true`. Each case holds the email, the rules or the thread, and the correct label.
- The 12 cases `ap01` to `ap12` test the approval mark (APR-2, `email_app_master_plan.md` §26.7 items 5 to 9). Each one has the label `approval` and a value of `apr_kind`. Four are direct asks (`direct`), and four are asks on Cc that name the owner (`cc_ask`). Two are Cc mails with no ask (`cc_no_ask`). Two are notices of a past approval (`past_approval`).
- The 2 cases `ap13` and `ap14` are approval asks from the owner's own staff (`internal_ask`). APR-2 gives them no mark, and task 6430 (APR-6) owns the change. The score shows them on their own line, "internal ask: known gap, task 6430". They are not part of the 12. The owner's side sent last, so production asks no mark there (`CLEAR`).
- The 8 cases `ap01rm` to `ap08rm` are the `email.rule_match` twins of `ap01` to `ap08`. They use the preset rules of `rules._PRESET_RULES`. A new single mail is not a conversation yet, so production asks its status only when the rule match picks a conversation rule. The score says, for each twin, whether the rule match picks one. The twins are outside the 12 and outside the vendor scores.
- `build_bodies.py`: builds one request body for each case. It calls the real builders `engine._rule_match_requests` and `replyzero._status_question`. So the state and the questions are the ones that production sends.
- `bodies.jsonl`: the output of `build_bodies.py`, with the flag `EMAIL_APPROVAL_ASK_ORGS` off. One line holds `{"case_id", "body"}`. The body is the JSON for `POST /api/operator/catalog/decide/try`.
- `bodies_approval.jsonl`: each `email.thread_status` case, with the flag on. The request also asks the boolean `approval`, and the state holds `mailbox_owner.name`. A thread whose last message is from the owner's side asks no mark, as in production.
- `score.py`: reads the two result files and prints the report. It uses only the standard library.
- `results_jev.jsonl` and `results_gemini.jsonl`: you add these after the run.

## How to run

1. Build the bodies. Use a Python that can import the gateway. Run it again after any change to `cases.json`.

   `python3 build_bodies.py`

2. Bind one vendor at a time to the `tier-decide` chain in the operator console. Send each line of `bodies.jsonl` to `POST /api/operator/catalog/decide/try`. Write one line for each answer:

   `{"case_id": "rm01", "status": 200, "latency_ms": 1432, "response": <the JSON of the door>}`

   Use the file `results_jev.jsonl` for Jev. Use `results_gemini.jsonl` for Gemini. Keep a failed call as a line too. Set `status` to the HTTP code and `response` to the error JSON.

3. Score.

   `python3 score.py`

   Use `--jev PATH` and `--gemini PATH` for other file names.

4. To test the approval mark, use one model: the `tier-decide` model of the deployment. Send `bodies.jsonl` and write `results_approval_off.jsonl`. Send `bodies_approval.jsonl` and write `results_approval_on.jsonl`. Then run `python3 score.py`. The report "approval mark (flag on)" shows the mark on the 12 new cases. It shows the status of the Cc cases too. It also compares the old status cases with the flag off and on. It also reports the rule-match twins from `results_approval_off.jsonl`. Record that result on task 6425 before APR-5.

## How the score reads an answer

The score copies the reading of the product. The source is `engine._read_rule_match` and `replyzero._read_status`.

- A rule matches at probability 0.5 or more. A rule that moves mail (ARCHIVE, MOVE_FOLDER, TRASH, MARK_SPAM) needs 0.7.
- A thread status that moves mail needs 0.7. Other statuses are always written.
- A case is correct when the matched rule set equals the label, or the status equals the label.
- The product acts on a case when at least one rule matches, or when the status reaches its bar.
- The product acts wrongly when it matches a rule that the label says is false. For a thread, it acts wrongly when it acts on a wrong status.
- A case with an error is not counted in the accuracy. The report lists each error.
- The approval mark is true at probability 0.7 or more, and false under it. In a run with the mark asked, a missing answer or a boolean with no probability makes the whole answer unreadable. The product does the same (§26.2 item 7).

## Limits

- A model that gives the same answer twice is not tested. Run each case more than once if you need that.
- Forty cases is a small set. Treat a gap of a few cases as noise. The ambiguous cases need a human eye.
- The conversation rule of the product (`conv` question) appears in two cases only.
- The correction notes and the sender history are empty in all cases.
