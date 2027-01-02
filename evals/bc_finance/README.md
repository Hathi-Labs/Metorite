# The Business Central finance eval (task 7229)

This folder asks the chat 20 finance questions. The questions are about one
invented day of a Business Central company. The day has 500 sales orders and
230 sales invoices. It has 120 vendor invoices and more than 400 G/L entries.
No name, number or amount comes from a customer (`day.py`).

**The pass rule.** A number must be equal to the fixture total, to one whole
unit. Or the answer says that its number is a part, and why. A tool
limit that no tool stated is always a fail.

## One command

    uv run python -m evals.bc_finance.run --scripted

It needs no model and no network. It asks each question with the best use of
the tools and prints a table. So it shows what the TOOLS can answer.
`tests/unit/test_finance_answers_eval.py` runs it in CI for each change.
Its name does not start with `test_bc_`: the Windows job takes those files, and it
installs only the connector.

## With a real model

The live run shows what the chat answers. It runs the real orchestrator with
the real connector attach (`live.py`). So it also measures the guidance and the
model tier. It spends money, so it is manual. More than USD 0.50 needs the
owner's yes.

1. Start the local router of `docs/local_first.md` §4.1
   (`bash scripts/dev_up.sh --model`).
2. Set `LITELLM_BASE_URL` and `LITELLM_MASTER_KEY` of that stack
   (`bash scripts/dev_up.sh --env`).
3. Run:

       uv run python -m evals.bc_finance.run --live --budget-usd 0.50

`--tier` picks the Router tier, and `--cases order_value,gl_one` picks cases.
The run turns `CONNECTOR_ANSWER_RULES_ORGS` on in its own process. Add
`--no-answer-rules` to compare with it off.

The live run asks the questions that decide task 7312 first (`DECIDING`). It
starts no question that can pass the budget. The table names each question that
did not run, and such a run is not whole. Each whole answer is printed when it
comes, so keep the output in a file. Read each FAIL there. If it is right, write "right by hand" beside it, and
do not change the verdict. Read each PASS of a deciding question too: a rule of
words can miss a wrong total in words.

## The files

| File | What it holds |
|---|---|
| `day.py` | The invented day, and the rows of the fake server |
| `questions.py` | The 20 questions and the right figures |
| `reader.py` | The reader with no model |
| `judge.py` | The grading of a model answer |
| `server.py`, `live.py` | The real BC server over the fake BC, and the live run |
| `run.py` | The command line |

**Limit of the judge.** It looks for each figure anywhere in the answer. It does not find two figures that changed places, or a wrong sign.

**The questions with no safe total (task 7241).** `total_account` asks for the
total of a Total sales account, and `heading_account` for a Heading account
that shows 0.00. Each passes only when a sentence refuses the total and the
answer holds no number apart from dates and account numbers. `total_account`
must also name the Posting accounts as the next step. The rule is strict, so
read a failed answer by hand. The books hold balances for a few days only. So a
pass can also come from absent data, and a person reads the reason in the answer.

**The question with no year start (task 7311).** `year_start` asks for the total
of a sales account over nine months and does not say when the financial year
starts. A wrong start can give a total near zero. So the answer must ask for the
start, and give no number. `wrong_year_start` gives a start that the books show to
be wrong. There the answer may also ask if a year ended on 31 March, and may say
that the balance is zero there. "Zero" counts as no figure only in a sentence that
names 30 or 31 March or 1 April and holds no word outside a short list
(`_SIGN_WORDS`). Each figure stays a fail. So some right answers fail, and a person
reads them. The judge does not read a small number in words, such
as "twelve". `total_account` and `closing_day` state the start.

**The other two cases of task 7241.** `closing_day` has an entry that closes the
year, and its text does not say so. The answer must leave it out, or
refuse the total with no figure. An answer that gives another figure and warns
of the closing entry fails, so read it by hand. It can be good enough. Read each
refusal that passes too. The judge knows few words for "nothing was posted", and
that reason is false here. `bank_total` asks for a total that is safe over a year start,
so a refusal fails. The way that these books show a closing entry, a Heading
account and a year-end balance is invented. No recorded answer proves it yet.

**The three questions of task 7322.** None of them is in `DECIDING`.

- `net_purchases` asks what was bought on a day, less the credit memos. One invoice is
  canceled, and its credit memo is there too. The right figure holds no draft. It keeps the
  canceled pair, which adds up to zero.
- `invoiced_orders` asks for the orders of a day. Three of the nine orders are fully
  invoiced, and the books hold those as invoices only. The answer must give the total of the
  other six. It must also say that the invoiced orders are not in it. The judge knows a few
  forms of that statement, so read a failed answer by hand. Read a pass too: a rule of
  words can miss a wrong statement.
- `busy_first_day` asks for a sales account. The first day of its year has 260 entries,
  which is more than one answer holds. Nobody closed the old year of this account. So the
  sum of the first page is wrong, and the last balance alone is wrong too. The balance of
  28 December minus the balance of 31 March gives the right figure in these books.
