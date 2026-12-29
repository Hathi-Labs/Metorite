# Decide vendor compare

This eval compares two decide vendors, Jev and Google gemini-decision-2. It uses the exact questions that the product asks about email.

## What it proves

It shows which vendor gives the better decision on the two email features that call `acb_llm.decide`:

- `email.rule_match`: does a user rule fit an email.
- `email.thread_status`: whose turn is it in a thread.

It reports accuracy, how often the product would act, and how often it would act wrongly. It also reports Brier score, calibration, latency and the model that answered.

It does not call a model. It does not use the network. The cases are synthetic. No real person or address appears in them.

## Files

- `cases.json`: 73 cases. 35 are `email.rule_match` and 38 are `email.thread_status`. Six are marked `"ambiguous": true`. Each case holds the email, the rules or the thread, and the correct label.
- The 12 cases `ap01` to `ap12` test the approval mark (APR-2, `email_app_master_plan.md` §26.7 items 5 to 9). Each one has the label `approval` and a value of `apr_kind`. Four are direct asks (`direct`), and four are asks on Cc that name the owner (`cc_ask`). Two are Cc mails with no ask (`cc_no_ask`). Two are notices of a past approval (`past_approval`).
- The 11 cases `ap13` to `ap23` are mail from a colleague of the owner (APR-6, task 6430). They are not part of the 12, and the score shows them on lines of their own.
  - The mark is true for four of them (`internal_ask`). `ap13` and `ap14` are direct asks. `ap19` asks the owner by name on Cc. In `ap20` a colleague forwards the quote of a vendor.
  - The mark is false for the other seven (`internal_no_ask`). `ap15` asks a third person, with the owner on Cc. `ap16` says that the approval happened. `ap17` asks for information. `ap18` comes from an address of the owner that is not connected. `ap21` is plain mail to another colleague. `ap22` asks another person, and the owner gets it through a list. `ap23` is a long thread with 25 people on Cc, and its request must still hold the customer's question.
- The 8 cases `ap01rm` to `ap08rm` are the `email.rule_match` twins of `ap01` to `ap08`. They use the preset rules of `rules._PRESET_RULES`. A new single mail is not a conversation yet, so production asks its status only when the rule match picks a conversation rule. The score says, for each twin, whether the rule match picks one. The twins are outside the 12 and outside the vendor scores. The 2 cases `ap13rm` and `ap14rm` are the twins of `ap13` and `ap14`, and they have a count of their own.
- `build_bodies.py`: builds one request body for each case. It calls the real builders `engine._rule_match_requests` and `replyzero._status_question`. So the state and the questions are the ones that production sends.
- `bodies.jsonl`: the output of `build_bodies.py`, with the flag `EMAIL_APPROVAL_ASK_ORGS` off. One line holds `{"case_id", "body"}`. The body is the JSON for `POST /api/operator/catalog/decide/try`.
- `bodies_approval.jsonl`: each `email.thread_status` case, with the flag on. The request also asks the boolean `approval`, and the state holds `mailbox_owner.name`. A thread whose last message is from the owner asks no mark, as in production. A thread whose last message is from a colleague asks the mark, and only that request holds the recipients of a colleague message. It holds them for the newest message only, and they do not count in the size budget of the thread. The field `to`, `cc` or `owner_cc_only` of a colleague message in `cases.json` stays out of each other body.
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

4. To test the approval mark, use one model: the `tier-decide` model of the deployment. Send `bodies.jsonl` and write `results_approval_off.jsonl`. Send `bodies_approval.jsonl` and write `results_approval_on.jsonl`. Then run `python3 score.py`. The report "approval mark (flag on)" shows the mark on the 12 new cases. It shows the status of the Cc cases too. It also compares the old status cases with the flag off and on. It also reports the rule-match twins from `results_approval_off.jsonl`. Record that result on task 6425 before APR-5, and the lines of the colleague cases on task 6430.

   Two commands send both files to the Console, with `curl` and `jq`. Each call spends the platform key and writes one audit row.

   First, put the token of an operator session (role admin) in a file that only you can read. The token then stays out of the process list and out of the shell history.

   ```bash
   HDR=$(umask 077; mktemp)
   IFS= read -rsp 'Operator session token: ' t; printf 'Authorization: Bearer %s\n' "$t" >"$HDR"; unset t
   ```

   Then set `CONSOLE_URL` to the Console of the deployment, and run the calls in the same shell. Set `ONLY` to run some of the cases. For the colleague cases it is `^(th09|ap1[3-9]|ap2[0-3]|ap1[34]rm)$`. The last line deletes the token file. If you stop the run early, delete the file yourself with `rm -f "$HDR"`.

   ```bash
   cd evals/decide_vendor_compare
   for pair in "bodies.jsonl results_approval_off.jsonl" "bodies_approval.jsonl results_approval_on.jsonl"; do
     read -r src dst <<<"$pair"; : >"$dst"
     jq -c --arg only "${ONLY:-.}" 'select(.case_id | test($only))' "$src" | while IFS= read -r line; do
       out=$(jq -c .body <<<"$line" | curl -sS -m 60 -w '\n%{http_code} %{time_total}' \
         -H @"$HDR" -H 'Content-Type: application/json' \
         --data-binary @- "$CONSOLE_URL/catalog/decide/try")
       jq -cn --argjson c "$(jq .case_id <<<"$line")" --arg m "${out##*$'\n'}" --arg b "${out%$'\n'*}" \
         '($m | split(" ")) as $x | {case_id: $c, status: ($x[0] | tonumber),
           latency_ms: (($x[1] | tonumber) * 1000 | round),
           response: (try ($b | fromjson) catch {detail: $b})}' >>"$dst"
     done
   done
   python3 score.py
   rm -f "$HDR"
   ```

   The line "APR-6 pass bar" says MET or NOT MET for §26.7 APR-6 item 11. It needs a full run, because it also reads the old status cases.

   A full run is 111 calls: 73 with the flag off and 38 with it on. The bodies are about 112,000 input tokens, at 4 characters for each token. On `native_gemini`, which makes one vendor call for each question, it is 303 vendor calls and about 146,000 input tokens. The colleague pattern is 26 calls and about 24,000 input tokens.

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
- 73 cases is a small set. Treat a gap of a few cases as noise. The ambiguous cases need a human eye.
- The conversation rule of the product (`conv` question) appears in two cases only.
- The correction notes and the sender history are empty in all cases.
