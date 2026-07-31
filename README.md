# templeton

A Claude Code plugin for investing at the point of maximum pessimism. It ranks an index's
constituents by multi-year CAGR to find the stocks the market has punished hardest, then
interrogates each from four adversarial angles before a judge returns one verdict:
**TEMPORARY**, **PERMANENT**, or **UNCLEAR**. The screen is deterministic Python (yfinance, no
API keys); the interrogation is agentic, so no single narrative goes unchallenged.

## Commands

| Command | What it does |
| --- | --- |
| `/templeton:hunt` | Screen → four-persona panel → judge → dated HTML report + `verdicts.json` |
| `/templeton:screen` | The ranked candidate table only, in seconds |

Natural language, not flags — `/templeton:hunt 3 years, analyze the 5 worst`. Bare invocation
means S&P 500, 5 years, scan the worst 100, deep-dive the worst 10. A **hard hit** is CAGR
≤ -20%/yr; worst performers that miss the bar are listed as **near-misses**, so a calm market
still yields a useful report.

## Panel agents

Each ships with the plugin and runs standalone too (`Use the forensic-accountant agent on WOLF`):

| Agent | Question | Returns |
| --- | --- | --- |
| `forensic-accountant` | Does it survive long enough for a recovery to matter? | `SURVIVES` / `DIES` |
| `moat-analyst` | Structurally broken, or cyclically depressed? | `TEMPORARY` / `PERMANENT` |
| `short-seller` | Steelmans permanent impairment, then says where it lands | `TEMPORARY` / `PERMANENT` |
| `contrarian` | Steelmans the maximum-pessimism buy, then says where it lands | `TEMPORARY` / `PERMANENT` |
| `judge` | Synthesizes the four | `TEMPORARY` / `PERMANENT` / `UNCLEAR` |

All return JSON matching [`docs/verdict-schema.md`](docs/verdict-schema.md) — stance,
confidence, thesis, prose case, evidence with real source URLs. Only the judge may say
`UNCLEAR`. The accountant's `DIES` is a veto forcing `PERMANENT`: a business that runs out of
money before the cycle turns never delivers the recovery to today's shareholders.

## Install

```
git clone https://github.com/ccomkhj/stock_interogation
claude plugin marketplace add ./stock_interogation
claude plugin install templeton@templeton --scope user
```

Sessions started inside the repo need none of this — `.claude/settings.json` enables it at
project scope. Scripts run via `uv` with inline (PEP 723) dependencies: no environment to
manage, no keys to configure.

## How a hunt runs

No approval gates. The cost ceiling — K × 5 agents — is stated before any are spawned. The
four personas run in parallel per stock, each given only the ticker so the reads stay
independent; the judge then reads that panel from disk with no web access of its own. Output
is `reports/YYYY-MM-DD-hunt.html` plus an appended run in `verdicts.json`, both meant to be
committed so verdicts can be diffed across runs. Raw output lands in
`.templeton/runs/YYYY-MM-DD/` for auditing. Zero hard hits spends nothing on agents; a screen
failure stops the run on the script's own error.

Design in `SPEC.md`; the shapes that cross stage boundaries in
[`docs/verdict-schema.md`](docs/verdict-schema.md).

## Development

Tests drive the CLI seams as subprocesses against offline fixtures — no network:

```
uv run --with pytest pytest tests/                                   # 81 tests
uv run --script scripts/screen.py --index nasdaq100 --years 3        # or --price-fixture FILE
uv run --script scripts/render_report.py --candidates C.json --verdicts WOLF.json
TEMPLETON_LIVE_TESTS=1 uv run --with pytest pytest tests/ -k live    # hits Wikipedia + Yahoo
```

## Not investment advice

An analytical verdict on whether a decline looks temporary or permanent — not a recommendation
to buy or sell, and no position sizing, portfolio tracking, or backtesting.
