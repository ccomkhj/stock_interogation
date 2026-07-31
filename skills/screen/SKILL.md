---
name: screen
description: Run only the deterministic contrarian stock screen — rank an index's constituents by multi-year CAGR and show the worst performers with hard hits (CAGR ≤ -20%/yr) flagged. Use when the user wants the ranked candidate table of beaten-down stocks without spending tokens on agent analysis.
---

# templeton:screen — deterministic screen only

Ranks an index's constituents by lookback CAGR and shows the scan set (the worst N),
with hard hits flagged and near-misses listed. No agents, no web search, no token spend
beyond this conversation — seconds, not minutes.

Accepts natural language, not flags: "nasdaq, last 3 years", "worst 50 of the S&P 500".
Bare invocation uses the defaults: S&P 500, 5-year lookback, scan the worst 100.

## Status: not yet implemented

The screen script does not exist yet — it lands in ticket 02 (`.scratch/templeton/issues/02-screen-tracer.md`).

Tell the user plainly:

> `/templeton:screen` isn't implemented yet — the plugin scaffold is in place (ticket 01),
> but the screen script arrives in ticket 02.

Then stop. Do **not** improvise a screen: no fetching prices by hand, no estimating CAGRs
from memory, no substituting web search for the deterministic script. Wrong numbers
presented confidently are the one failure mode this tool exists to avoid.
