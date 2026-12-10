# Founder direction: how others help a company know itself and steer to a goal (2026-12-08)

> **For:** `specs/proactive_agent.md` §13, prepared work (D262). D262 withdrew the Compass plan that this note first served (WS-DIR, epic task 5708). §8 records what Compass took. §9 records what prepared work takes. The research comments of 2026-12-08 on task 5304 hold the same rounds.

> **Method.** Four rounds of web research on 2026-12-08, by research agents and by hand. Few source pages were read in full. Each row marks its source type. A row marked **Not verified** rests on a summary, or on a page that quotes the source.

## 1. The question

The owner wants Aroh to understand a company the way a CFO, a revenue head and a CEO do. Aroh must then help the founder take the company to a destination: an IPO, a sale, or a lifestyle business. The plan must change when the market, the goal or the business changes. This note records what others do, and what Compass takes.

## 2. Round 1: AI labs and vendors on a model of the business

| Source | Type | What it says | We take | We skip, or the limit |
|---|---|---|---|---|
| Palantir, "Why ontology" (palantir.com/docs/foundry/ontology/why-ontology) | Vendor docs, read in full | Objects, links and actions. Agents stage actions for a person to review. Decisions and outcomes are kept | A person approves each act. Decisions are recorded | A large-firm platform with forward-deployed engineers |
| Microsoft Fabric IQ (learn.microsoft.com/en-us/fabric/iq/overview) | Vendor docs, read in full. Preview | An ontology made from existing measures, with rules in plain words | Plain-word rules. A proposal comes first | In preview |
| Google, Looker semantic layer with Gemini | Vendor blog | KPI questions go to defined metrics, not to free SQL | One definition of each measure, computed in code | **Not verified** on the source page |
| a16z, "Your data agents need context" (a16z.com/your-data-agents-need-context) | Investor essay, read in full | Draft from data, people refine, expose through MCP, learn from corrections | The loop that the company model already follows | No accuracy numbers |
| Anthropic and Andon Labs, Project Vend 2 (anthropic.com/research/project-vend-2) | Lab research note, read in full | An AI "CEO" agent approved lenient requests about 8 times as often as it refused them. Checklists and separate roles helped | Limits in code. The founder decides | A tiny shop |
| Vals AI Finance Agent benchmark, as Anthropic cites it | Vendor-cited | The best model scores about 64% | Code computes every figure | **Not verified** on the benchmark page |
| McKinsey, the agentic organization (2026 survey) | Consulting, summary only | About 80% report personal gains. 37% report better EBIT | Measure company results, not activity | **Not verified** |
| Zoho Zia, QuickBooks, Accounting Seed collections agents | Vendor pages | Overdue flags, DSO tips, a cash projection | The baseline of a small-firm "AI CFO" | Ledger only. **Not verified** |

## 3. Round 2: how professionals read a company, and how firms align people

| Source | Type | We take |
|---|---|---|
| McKinsey, "Selecting P&L-linked KPIs for industrial transformations" | Practitioner | The value driver tree: revenue, variable cost, fixed cost and the cash cycle, each with the roles that move it |
| Horngren, Datar and Rajan, *Cost Accounting: A Managerial Emphasis* | Textbook | Cost behaviour, contribution margin and break-even. A person certifies the cost split |
| CMA data and drawing power (cleartax.in/s/credit-monitoring-arrangement-cma) | Third-party guide | What an Indian bank reads: working capital and drawing power. **Not verified:** no RBI source document |
| OKRs (Grove, Doerr), the Balanced Scorecard (Kaplan and Norton, HBR 1996), Hoshin Kanri (Akao, 1991), 4DX (McChesney and others, 2012), EOS (Wickman, *Traction*) | Practitioner, from summaries | All five run one loop: a few goals, lead measures, one owner, a scoreboard, a steady review. AI runs the scoreboard and the follow-up. People set the strategy |
| Ordóñez and others, "Goals Gone Wild" (*Academy of Management Perspectives*, 2009) | Academic | A guard measure beside each target |
| Goldratt, *Critical Chain* (1997). Reinertsen, *The Principles of Product Development Flow* (2009) | Practitioner | Alert when a delay moves a date that money depends on. Price a delay per week |
| Horvitz, "Principles of Mixed-Initiative User Interfaces" (CHI 1999) | Academic | Act, ask or stay quiet, by expected value. **Not verified:** the formulas were not read |
| Lu and others, ProactiveBench (arXiv 2410.12361). Chen and others (arXiv 2410.04596). Liu and others (arXiv 2501.00383) | Academic, abstracts only | The best model is wrong on about a third of its proposals. Keep a budget. Speak above a threshold |
| Poly and others, overridden alerts (*JMIR Medical Informatics*, 2020) | Academic, abstract only | Override rates of 46% to 96%. Fit alerts to the role |

## 4. Round 3: the revenue seat and the value flow

| Source | Type | We take |
|---|---|---|
| Sequoia Capital, "Writing a Business Plan" (sequoiacap.com/article/writing-a-business-plan) | Practitioner | The order of a plan: market, competition, business model, financials |
| Porter, "The Five Competitive Forces That Shape Strategy" (HBR, January 2008) | Academic and practitioner | The industry layer, kept to what the owner states in rungs 1 to 3 |
| Marn and Rosiello, "Managing Price, Gaining Profit" (HBR, 1992) | Practitioner | In a sample of 2,463 companies, 1% of price lifted operating profit about 11%, against about 3.3% for 1% of volume. **Not verified:** pages that quote the study, and one page gives 8.7% |
| van der Kooij, *Revenue Architecture* (2023), the "bowtie" | Vendor | Repeat and expansion as one measured system |
| Little, "A Proof for the Queuing Formula: L = λW" (*Operations Research* 9(3), 1961) | Academic | Value waiting = flow × time, for each stage of the flow |
| Richards and Laughlin, "A Cash Conversion Cycle Approach to Liquidity Analysis" (*Financial Management* 9(1), 1980) | Academic | The cash cycle |
| Rother and Shook, *Learning to See* (1999). Goldratt and Cox, *The Goal* (1984). van der Aalst, *Process Mining* (2016) | Practitioner and academic | The flow from enquiry to cash, drawn from records (rung 4) |
| Gong, Clari, Klue, Crayon | Vendor pages | Each tool serves one seat in a large firm. **Not verified** |

## 5. Round 4: founder destinations

| Source | Type | What it says | We take |
|---|---|---|---|
| NSE circular NSE/CML/65739, 23 Dec 2024 (nsearchives.nseindia.com/content/circulars/CML65739.pdf) | Source document, read in full | NSE Emerge: EBITDA of ₹1 crore from operations in 2 of the last 3 years, positive net worth, positive FCFE in 2 of 3 years, post-issue paid-up capital up to ₹25 crore, a 3-year record, a promoter holding of at least 20%, an offer for sale up to 20% | The IPO line of §5.2 of the spec |
| SEBI consultation paper, 14 Oct 2026 (sebi.gov.in) | Source document, **a proposal** | Eligibility by market cap, an average operating profit of ₹3 crore, no compulsory market making | Show as "proposed" until a notification |
| Exit Planning Institute, the 5-4-3-2-1 white paper | Practitioner, read in full | The wealth gap, the profit gap and the value gap. Four capitals. A new score every 90 days | The quarterly cadence. The wealth gap is Later |
| Value Builder (Warrillow, *Built to Sell*) | Vendor | Eight drivers: financial performance, growth, no single dependency, cash flow, recurring revenue, a moat, customer satisfaction, owner independence | The drivers as a checklist for the sale path. Not its multiples, which are self-reported |
| IBBA Market Pulse. Indian broker guides | Brokers, indicative | About 2.8 to 3.3× SDE for very small firms, and 5.3 to 5.8× EBITDA at mid size. Indian guides say 3 to 8× and disagree | Value is a range that a person enters and confirms |
| Value Builder, BizEquity, Carta, Qapita, EquityList | Vendor pages | All work from typed-in data, or from a cap table | Our edge: drivers kept current from the books, the CRM and the calendar |

**Not verified:** the BSE SME criteria, and the independent-director rule for SME listings.

## 6. Round 4: adaptive plans, and AI as an advisor

| Source | Type | We take |
|---|---|---|
| McGrath and MacMillan, "Discovery-Driven Planning" (HBR 1995) | Practitioner, from summaries | The plan as a list of assumptions with tests and checkpoints (DIR-7) |
| Planning against operating variance, in management accounting | Textbook | The miss split (DIR-8) |
| Beyond Budgeting (Hope and Fraser, Bogsnes) | Practitioner, from summaries | Keep the forecast, the target and the allocation apart |
| Dell'Acqua and others, the "jagged frontier" study (library.hbs.edu working knowledge summary) | Peer-reviewed per HBS | Inside the frontier, AI helped. On a strategy-style task outside it, people with AI were less accurate. The founder owns the strategy. **Not verified:** the exact points, which sources state differently |
| arXiv 2505.02151, arXiv 2602.20440 | Preprints | AI raises overconfidence, and drifts toward the answer that a user signals. Show a range first. Run a case-against pass (DIR-11) |
| Ninety, Bloom Growth, Cascade, Quantive, Fathom, Jirav, Runway, Causal | Vendor pages, a small sample | EOS tools hold the cadence, with no assumptions or pivots. Planning tools hold the numbers, without the goals. No product runs the whole loop |

## 7. The experience

| Source | Type | We take |
|---|---|---|
| PayNearby MSME Digital Index 2025 | Survey, summary | The smartphone is the main business device for 71% of MSMEs. Phone first |
| A report on WhatsApp use by MSMEs (Entrepreneur India) | Press headline | 97% use WhatsApp. A WhatsApp line is Later. **Not verified:** headline only |
| Amershi and others, "Guidelines for Human-AI Interaction" (CHI 2019, microsoft.com/research) | Academic | Say what the system can do and how well. Explain why. Make it easy to correct and to dismiss |
| Amabile and Kramer, *The Progress Principle* (HBR 2011, book) | Academic, summaries | Progress on meaningful work motivates the most. A setback weighs two to three times more. Show progress, and treat a setback gently |

## 8. What Compass takes, in one list

1. The destination as the root of every measure.
2. Figures computed in code from the books, each with a source.
3. A plan made of assumptions, with the miss split and plan versions.
4. The founder decides, and Mira argues the case against.
5. One monthly ritual, phone first, and calm.
6. What Aroh cannot see is part of the answer.

## 9. Prepared work: what others do (2026-12-09)

The owner moved the focus from direction to execution. Mira prepares the work that arrives, and a person approves each act that leaves the company. Three patterns came from search. Few pages were read in full, so each row marks its source type.

| Source | What it does | What we take | Source type |
|---|---|---|---|
| Vendors of quote automation: NeenOpal, Cassidy, Digifabster, Wonderchat, Sia Partners | Read an enquiry, find the items, and draft a quote | A person reviews each price before the quote goes out. Every vendor keeps this step | **Not verified.** Search results. The time savings are self-reported |
| Superhuman "Auto Drafts" | Puts a ready reply in the thread. It never sends without a tap | The draft lives where the person already reads. One tap sends it. This is rung 1 | **Not verified.** A search result, and the page was not read |
| LangChain "Agent Inbox" | One inbox for each act that an agent holds for a person | Not taken. Prepared work goes to My Day and the app of each object, and we add no second inbox | **Not verified.** A search result, and the page was not read |

**What prepared work takes, in one list.** A draft in the place where the person works. A person approves each outside send. One card for one thread, and at most 5 cards of one kind. `specs/proactive_agent.md` §13 holds the rule and the ladder.
