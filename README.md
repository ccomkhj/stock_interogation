# templeton

A Claude Code plugin for investing at the point of maximum pessimism. `templeton` ranks an
index's constituents by multi-year CAGR to find the stocks the market has punished hardest,
then interrogates each deep wreck from four adversarial angles — a forensic accountant asking
whether it survives, a moat analyst asking whether the business is structurally broken, a
short-seller steelmanning permanent impairment, and a Templeton contrarian steelmanning the
buy — before a judge synthesizes one verdict per stock: TEMPORARY, PERMANENT, or UNCLEAR. The
screen is deterministic Python (yfinance, no API keys) so the numbers are reproducible; the
interrogation is agentic so the narrative gets stress-tested from more than one direction.
Every run writes a dated HTML report and appends to `verdicts.json`, so you can watch a
stock's verdict move between runs.

## Commands

| Command | What it does |
| --- | --- |
| `/templeton:hunt` | Full pipeline: screen → four-persona panel → judge → dated HTML report |
| `/templeton:screen` | Deterministic screen only — the ranked candidate table, in seconds |

Both take natural language rather than flags:

```
/templeton:screen nasdaq, last 3 years
/templeton:hunt 3 years, analyze the 5 worst
```

Bare invocation uses the defaults: S&P 500, 5-year lookback, scan the worst 100, deep-dive
the worst 10. A **hard hit** is a lookback CAGR ≤ -20%/yr (roughly -67% cumulative over five
years); worst performers that miss that bar are still listed as **near-misses**, so a calm
market never yields an empty report.

## Panel agents

The five agents that do the interrogating ship with the plugin and can be run on their own,
not just as part of a hunt — useful for a second opinion on a single name:

| Agent | Question it answers | What it returns |
| --- | --- | --- |
| `forensic-accountant` | Does it survive long enough for a recovery to matter? | stance `SURVIVES` / `DIES` |
| `moat-analyst` | Structurally broken, or cyclically depressed? | stance `TEMPORARY` / `PERMANENT` |
| `short-seller` | Steelmans permanent impairment, then says where it lands | stance `TEMPORARY` / `PERMANENT` |
| `contrarian` | Steelmans the maximum-pessimism buy, then says where it lands | stance `TEMPORARY` / `PERMANENT` |
| `judge` | Synthesizes the four into one conclusion | verdict `TEMPORARY` / `PERMANENT` / `UNCLEAR` |

```
Use the forensic-accountant agent on WOLF
```

Each returns JSON matching [`docs/verdict-schema.md`](docs/verdict-schema.md) — stance,
confidence, one-line thesis, prose case, and evidence with real source URLs. Only the judge
may return `UNCLEAR`; a persona that cannot tell says so through `confidence: "low"`. The
accountant's `DIES` is a veto: it forces the judge to `PERMANENT` at any confidence, because
a business that runs out of money before the cycle turns never delivers the recovery to
today's shareholders.

## Install

**Working in this repo:** nothing to do. `.claude/settings.json` declares the local
marketplace and enables the plugin at project scope, so both commands are available in any
Claude Code session started here.

**Using it elsewhere:** add the marketplace from wherever you cloned this, at whatever scope
suits you (`--scope user` makes it available in every project):

```
claude plugin marketplace add /path/to/stock_interogation
claude plugin install templeton@templeton --scope user
```

The screen script runs through `uv` with inline (PEP 723) dependencies, so there is no Python
environment to manage and no API keys to configure.

## Status

Scaffold only (ticket 01). Both commands currently respond with a not-yet-implemented notice
rather than improvising numbers. Remaining work: the screen script (02), report renderer
(03), persona agents (04), and the hunt pipeline (05) — 02, 03 and 04 are independent and can
be built in parallel. See `SPEC.md` for the full design and
[`docs/verdict-schema.md`](docs/verdict-schema.md) for the pinned shapes that cross stage
boundaries (persona verdicts, judge verdicts, `verdicts.json`).

## Not investment advice

The output is an analytical verdict on whether a decline looks temporary or permanent. It is
not a recommendation to buy or sell anything, and it does no position sizing, portfolio
tracking, or backtesting.
