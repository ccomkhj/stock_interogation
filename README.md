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

## What a hunt does

Both commands are complete. A hunt runs start to finish without asking you anything:

1. **Screen** — `scripts/screen.py` ranks the index live through yfinance and picks the
   deep-dive set: the K worst hard hits, never padded with near-misses.
2. **Cost ceiling** — stated before a single agent is spawned: K × 5 (four personas and a
   judge per stock).
3. **Panel** — the four personas run in parallel per stock, each getting only the ticker, so
   the four reads stay independent.
4. **Judge** — runs once that stock's panel is in, reading the panel from disk with no web
   access of its own.
5. **Report** — `reports/YYYY-MM-DD-hunt.html` plus an appended run in `verdicts.json`, both
   in your working directory, both meant to be committed.

Raw screen and agent output lands in `.templeton/runs/YYYY-MM-DD/` if you want to audit a
run; it is scratch, not a deliverable. Zero hard hits spends nothing on agents and still
writes the near-miss report. A screen failure stops the run with the script's own error —
nothing downstream is worth having if the numbers are wrong.

See `SPEC.md` for the full design and [`docs/verdict-schema.md`](docs/verdict-schema.md) for
the pinned shapes that cross stage boundaries (persona verdicts, judge verdicts,
`verdicts.json`).

## Development

Tests drive the CLI seams as subprocesses against offline fixtures — no network, no Yahoo:

```
uv run --with pytest pytest tests/
```

The screen can be run directly, live or against a price fixture:

```
uv run --script scripts/screen.py --index nasdaq100 --years 3 --scan-worst 25
uv run --script scripts/screen.py --price-fixture path/to/prices.json
```

So can the renderer, over a screen document and one `--verdicts` per deep-dived stock — which
is how a hunt calls it, and how you re-render a run whose report you deleted:

```
uv run --script scripts/render_report.py --candidates .templeton/runs/2026-07-31/candidates.json \
    --verdicts .templeton/runs/2026-07-31/WOLF.json
```

There is one live check, skipped by default, that each registered index still parses from
Wikipedia and prices through Yahoo:

```
TEMPLETON_LIVE_TESTS=1 uv run --with pytest pytest tests/ -k live
```

## Not investment advice

The output is an analytical verdict on whether a decline looks temporary or permanent. It is
not a recommendation to buy or sell anything, and it does no position sizing, portfolio
tracking, or backtesting.
