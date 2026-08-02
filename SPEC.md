# Spec: `templeton` — contrarian stock screener + persona interrogation plugin

Status: ready-for-agent

## Glossary

- **Hunt**: the full pipeline — screen → panel → judge → report.
- **Screen**: the deterministic price-based filtering stage.
- **Scan set**: the N worst performers (by lookback CAGR) drawn from the index universe. Default N=100.
- **Hard hit**: a scan-set stock whose lookback CAGR ≤ -20%/yr.
- **Near-miss**: a scan-set stock that ranks among the worst but does not clear the hard-hit threshold.
- **Deep-dive set**: the K worst candidates sent to the panel. Default K=10. Hard hits fill the set first; near-misses pad it only if fewer than K hard hits exist is NOT the behavior — see Implementation Decisions (deep-dive set = worst K hard hits; if none, report shows near-misses without panel analysis).
- **Panel**: the four persona subagents run per deep-dive stock.
- **Judge**: the synthesis agent producing the final per-stock verdict.
- **Verdict**: TEMPORARY | PERMANENT | UNCLEAR, with confidence and rationale.
- **Accountant veto**: forensic-accountant "does not survive" ⇒ verdict forced to PERMANENT.
- **Standard of proof**: the verdicts are asymmetric. A multi-year decline is presumed to be the market pricing real information, so TEMPORARY must be proven, PERMANENT must be shown, and UNCLEAR is where a record that established neither honestly lands. Absence of evidence of impairment is not evidence of cyclicality.
- **Gates**: the four conditions all required before the judge may return TEMPORARY — accountant SURVIVES, moat analyst TEMPORARY, a dated recovery mechanism named in the evidence, and the short-seller's strongest claim answered by evidence. Necessary, not sufficient; recorded per stock whatever the verdict, so a report says which test each stock failed.
- **Confidence rubric**: confidence is assigned from countable properties of the record (evidence entries, how many are primary sources, staleness), identically across all five agents, so the judge compares like with like. Pinned in `docs/verdict-schema.md` and enforced where it is machine-checkable.

## Problem Statement

As a value investor following John Templeton's "maximum pessimism" philosophy, I want to systematically find stocks that have been severely punished by the market over multiple years and understand *why* — but doing this by hand is slow and biased. Screening hundreds of tickers for multi-year drawdowns is tedious, and once I have candidates, a single analysis (mine or one LLM pass) tends to anchor on one narrative. I need a repeatable tool that both finds the wrecks and interrogates each one from adversarial angles to distinguish temporarily impaired businesses (potential contrarian buys) from permanently broken ones (value traps).

## Solution

A Claude Code plugin named `templeton`, installable from this repo via a local marketplace. It provides two commands:

- `/templeton:hunt` — runs the full pipeline: a deterministic Python screen ranks an index's constituents by multi-year CAGR, flags hard hits (CAGR ≤ -20%/yr), then a panel of four adversarial persona subagents (forensic accountant, moat analyst, short-seller, Templeton contrarian) researches each deep-dive candidate via web search, and a judge synthesizes a TEMPORARY / PERMANENT / UNCLEAR verdict per stock. The run produces a dated local HTML report rendered from a bundled reference template, and appends structured verdicts to a machine-readable history file (`verdicts.json`).
- `/templeton:screen` — runs only the deterministic screen and shows the ranked candidate table.

Both commands accept natural-language arguments ("nasdaq, last 3 years, only analyze the 5 worst") which the skill translates into the screen script's descriptive long flags. Bare invocation uses defaults: S&P 500, 5-year lookback, scan the worst 100, deep-dive the worst 10.

## User Stories

1. As a value investor, I want to run `/templeton:hunt` with no arguments, so that I get a full contrarian analysis with sensible defaults (S&P 500, 5 years, deep-dive 10) without memorizing any syntax.
2. As a value investor, I want to phrase options in natural language ("look back 3 years on the nasdaq, analyze the 5 worst"), so that I never need to learn flags.
3. As a value investor, I want the screen to rank an entire index's constituents by lookback CAGR and take the worst N as the scan set, so that the most-beaten-down names always surface even when few clear the hard-hit threshold.
4. As a value investor, I want hard hits defined as lookback CAGR ≤ -20%/yr, so that the deep-dive focuses on genuine deep wrecks (~-67% cumulative over 5 years).
5. As a value investor, I want the report to also show near-misses (worst performers that didn't clear the threshold), so that a calm market never produces an empty, useless report.
6. As a value investor, I want the panel stage capped at the K worst candidates, so that the cost of a run is bounded and known before it starts.
7. As a value investor, I want each deep-dive stock examined by a forensic accountant persona (debt, cash burn, dilution, survival), so that balance-sheet death risk is assessed independently of narrative.
8. As a value investor, I want each deep-dive stock examined by a moat analyst persona, so that I learn whether the business model is structurally broken or cyclically depressed.
9. As a value investor, I want each deep-dive stock examined by a short-seller persona that steelmans the permanent-impairment case, so that the bull case is stress-tested.
10. As a value investor, I want each deep-dive stock examined by a Templeton-contrarian persona that steelmans the maximum-pessimism buy case, so that the bear case is stress-tested too.
11. As a value investor, I want each persona to return a structured verdict with confidence and cited evidence, so that the judge synthesizes comparable inputs rather than free-form essays.
12. As a value investor, I want a judge to synthesize the panel into TEMPORARY / PERMANENT / UNCLEAR with rationale and noted dissent, so that I get one actionable conclusion per stock without losing minority opinions.
13. As a value investor, I want the accountant's "does not survive" finding to veto to PERMANENT regardless of the panel, so that great-business-but-dies-first value traps are never labeled TEMPORARY.
14. As a value investor, I want each run to write a dated local HTML report rendered from a bundled reference template, so that every report has an identical, familiar structure I can open in a browser.
15. As a value investor, I want each run to append per-stock verdicts to `verdicts.json`, so that I can diff runs over time (e.g., a stock moving from UNCLEAR to TEMPORARY).
16. As a value investor, I want the report to show each persona's case alongside the judge's rationale, so that I can audit how the verdict was reached.
17. As a value investor, I want `/templeton:screen` to run just the deterministic screen, so that I can eyeball the ranked list in seconds without spending tokens on agents.
18. As a value investor, I want the screen to fail loudly with a clear message when the data source (yfinance) breaks or returns garbage, so that I never act on silently wrong numbers.
19. As a value investor, I want the index universe configurable (S&P 500 default; others selectable), so that I can hunt in different ponds.
20. As a plugin user, I want to install `templeton` from this repo via `/plugin` using a local marketplace manifest, so that setup is one step with no API keys.
21. As a plugin user, I want the screen script to declare its dependencies inline and run via `uv`, so that I don't manage a Python environment.
22. As a plugin user, I want commands namespaced as `/templeton:hunt` and `/templeton:screen`, so that they don't collide with other plugins.
23. As a value investor, I want the hunt to run end-to-end without approval pauses, so that I can kick it off and read the report when it's done.
24. As a value investor, I want panel personas to run in parallel per stock, so that a 10-stock deep-dive completes in reasonable wall-clock time.
25. As a developer of the plugin, I want the screen's ranking/filtering logic testable offline against fixture price data, so that tests are deterministic and don't depend on Yahoo.
26. As a developer of the plugin, I want the report renderer testable offline against fixture verdicts, so that template regressions are caught without running agents.

## Implementation Decisions

- **Packaging**: repo root is the plugin. `.claude-plugin/plugin.json` (name `templeton`) plus `.claude-plugin/marketplace.json` for local install. Skills `hunt` and `screen`; five agent definitions (forensic-accountant, moat-analyst, short-seller, contrarian, judge); one screen script; one bundled HTML report template. The repo is git-initialized as a standalone repository (it currently sits inside the `$HOME` git repo; it must be extracted like `agent-drawing` was).
- **Screen stage**: a single Python script run via `uv run` with inline (PEP 723) dependencies, using yfinance for batch price history. No API keys. Flow: fetch index constituents (default S&P 500), batch-download lookback-window prices, compute per-ticker CAGR, rank ascending, emit the scan set (worst N, default 100), flag hard hits (CAGR ≤ -20%/yr). Output is a JSON candidates document consumed by the skill; it includes both hard hits and near-misses with their CAGRs so the report is informative even with zero hard hits.
- **Deep-dive set**: the K worst hard hits (default 10). If fewer than K hard hits exist, only actual hard hits are analyzed; near-misses are reported but not sent to the panel (they haven't met the user's bar, and this keeps cost proportional to genuine signal).
- **Argument UX**: skills accept natural language and translate to the script's descriptive long flags (`--index`, `--years`, `--scan-worst`, `--deep-dive`). No single-letter flags anywhere. SKILL.md documents example invocations, not a flag table.
- **Panel orchestration**: for each deep-dive stock, the four persona agents are spawned in parallel; each uses web search (news, filings, earnings, guidance) and returns a structured verdict: stance (temporary/permanent lean or survives/dies for the accountant), confidence, key evidence. The judge runs after the panel per stock, applies the accountant veto, and emits verdict + rationale + dissent.
- **Verdict vocabulary**: TEMPORARY | PERMANENT | UNCLEAR, with confidence (low/medium/high). Fixed enum so `verdicts.json` is diffable across runs.
- **Asymmetric decision rule**: the panel is tuned for a rare true positive rather than a broad watchlist, because the two errors do not cost the same — a false TEMPORARY buys a value trap, a false PERMANENT skips one of hundreds of candidates. TEMPORARY therefore carries a burden of proof (the five gates, one of which is a price test) and a confidence ceiling drawn from the two seats whose reads it depends on, while UNCLEAR is a first-class result rather than a fallback. A run returning no TEMPORARY is expected output, not a failed run.
- **Report**: rendered to `reports/YYYY-MM-DD-hunt.html` from the bundled reference template — summary table (ticker, CAGR, verdict, confidence, one-line thesis), near-miss table, then per-stock sections with each persona's case and the judge's rationale. The template is the single source of report structure so successive runs are visually identical. Reports and `verdicts.json` are committed to git (history is the point).
- **`verdicts.json`**: append-only run history — run date, parameters, and per-stock verdict records. Future runs may read it to note verdict changes.
- **Failure posture**: the screen script validates its own output (constituent count sanity, non-empty price frames, NaN handling) and exits non-zero with a human-readable error when yfinance misbehaves; the skill surfaces that error verbatim and stops rather than improvising numbers.
- **No remote**: standalone git repo with no remote until the user creates one; commit normally, never push.

## Testing Decisions

Tests assert external behavior at CLI seams only — never internal functions, so the script internals can be refactored freely.

- **Seam 1 (primary): the screen script CLI.** The script accepts an injectable offline price source (a fixture file of per-ticker price history) in place of live yfinance download. Tests invoke the CLI against fixtures and assert on the emitted candidates JSON: ranking order, CAGR math (known inputs → known outputs), hard-hit threshold boundary cases (exactly -20%/yr), scan-set truncation to N, deep-dive truncation to K, behavior with zero hard hits, and loud failure (non-zero exit + message) on empty/garbage price data.
- **Seam 2 (secondary): the report renderer CLI.** Rendering verdicts-plus-candidates fixtures through the bundled template and asserting the HTML contains the expected sections, verdict rows, and near-miss table; also that a zero-hard-hit run still renders a valid report.
- LLM stages (skills, personas, judge) are not automatically tested; their contracts are enforced by structured-output instructions in the agent definitions, and the deterministic seams on either side keep them auditable.
- Prior art: none — greenfield repo; pytest is the assumed runner, mirroring the user's other Python projects (e.g. `dicom_annotator`'s CLI-level tests).

## Out of Scope

- Buy/sell recommendations, position sizing, portfolio tracking, or any brokerage integration. The output is an analytical verdict, not investment advice. The `margin_of_safety` gate is not an exception to this: the panel is asked whether the record shows a discount to normalised value, which is part of the impairment question, not a view on whether the reader should own the shares or in what size.
- Paid or keyed data APIs (FMP, Polygon, Alpha Vantage) and structured fundamental statements; qualitative research is web-search-based.
- Non-index universes beyond a user-supplied configurable index list (e.g., full-exchange scans, KOSPI support can come later).
- Backtesting the strategy or verdict accuracy scoring.
- Scheduling/automation (e.g., cron routines) — the plugin is invoked manually; a routine can wrap it later.
- Publishing the report as a hosted artifact; reports are local files only.
- Interactive report features requiring a server; the HTML is static.

## Further Notes

- yfinance is unofficial and Yahoo periodically breaks it; the loud-failure posture exists specifically so breakage is obvious. If it becomes chronic, swapping the price source behind the screen script's CLI is the intended evolution path (Seam 1 makes this safe).
- A -20%/yr CAGR bar is deliberately harsh (~-67% cumulative over 5y); the user chose it knowingly. The near-miss table is the pressure valve that keeps calm-market runs useful.
- Panel cost ceiling is K × 5 agents (personas + judge), known before the run starts; the natural-language layer lets the user raise K deliberately ("be thorough").
