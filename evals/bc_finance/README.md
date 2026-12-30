# The Business Central finance eval (task 7229)

This folder asks the chat 12 finance questions. The questions are about one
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
`tests/unit/test_bc_finance_eval.py` runs it in CI for each change.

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

## The files

| File | What it holds |
|---|---|
| `day.py` | The invented day, and the rows of the fake server |
| `questions.py` | The 12 questions and the right figures |
| `reader.py` | The reader with no model |
| `judge.py` | The grading of a model answer |
| `server.py`, `live.py` | The real BC server over the fake BC, and the live run |
| `run.py` | The command line |

**Limit of the judge.** It looks for each figure anywhere in the answer. It does not find two figures that changed places, or a wrong sign.

**The question with no safe total (task 7241).** It asks for the total of a
Total account. It passes only when a sentence refuses the total and the answer
holds no number apart from dates and the account
number. The rule is strict, so read a failed answer by hand. The books
hold balances for two days only. So a pass can also come from absent data, and
a person reads the reason in the answer.
