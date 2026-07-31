---
name: hunt
description: Run the full templeton contrarian hunt — screen an index for multi-year wrecks, then interrogate each deep-dive candidate with a four-persona adversarial panel and a judge, producing a dated HTML report. Use when the user explicitly asks for a contrarian stock hunt or full persona analysis.
disable-model-invocation: true
---

# templeton:hunt — the full pipeline

Screen → panel → judge → report, in one uninterrupted run.

1. **Screen** — rank an index's constituents by lookback CAGR, flag hard hits (CAGR ≤ -20%/yr).
2. **Panel** — for each of the K worst hard hits, four personas research in parallel:
   forensic accountant, moat analyst, short-seller, Templeton contrarian.
3. **Judge** — synthesizes each panel into TEMPORARY | PERMANENT | UNCLEAR with rationale
   and dissent; the accountant's "does not survive" vetoes to PERMANENT.
4. **Report** — a dated `reports/YYYY-MM-DD-hunt.html`, plus an append to `verdicts.json`.

Accepts natural language, not flags: "nasdaq, 3 years, analyze the 5 worst", "be thorough".
Bare invocation uses the defaults: S&P 500, 5-year lookback, scan the worst 100,
deep-dive the worst 10. Cost ceiling is K × 5 agents, known before the panel starts.

## Status: not yet implemented

The pipeline lands in ticket 05 (`.scratch/templeton/issues/05-hunt-pipeline.md`), and depends
on the screen (02), the renderer (03), and the persona agents (04).

Tell the user plainly:

> `/templeton:hunt` isn't implemented yet — the plugin scaffold is in place (ticket 01), but
> the pipeline needs the screen (02), renderer (03) and persona panel (04) first.

Then stop. Do **not** improvise the hunt: no hand-picked tickers, no recalled CAGRs, no
free-form persona role-play in place of the real panel. An analysis that looks like a
templeton report but wasn't produced by one is worse than no report.
