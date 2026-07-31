---
name: screen
description: Run only the deterministic contrarian stock screen — rank an index's constituents by multi-year CAGR and show the worst performers with hard hits (CAGR ≤ -20%/yr) flagged. Use when the user wants the ranked candidate table of beaten-down stocks without spending tokens on agent analysis.
---

# templeton:screen — deterministic screen only

Ranks an index's constituents by lookback CAGR and shows the scan set (the worst N),
with hard hits flagged and near-misses listed. No agents, no web search — seconds, not
minutes. Every number in your output comes from the script; you compute none of them.

Accepts natural language, not flags: "nasdaq, last 3 years", "worst 50 of the S&P 500".
Bare invocation uses the defaults: S&P 500, 5-year lookback, scan the worst 100.

## 1. Translate the request

The screen script is `scripts/screen.py`, two directories up from this skill file (use the
skill's own base directory to resolve it — do not guess an absolute path). Run it through
`uv`, which resolves its inline dependencies:

```
uv run --script <plugin root>/scripts/screen.py [options]
```

Map what the user said onto the descriptive long flags. Never show them the flags; they
asked in prose and should get a table back.

| They said | You run |
| --- | --- |
| _(nothing)_ | `uv run --script .../screen.py` |
| "nasdaq, last 3 years" | `--index nasdaq100 --years 3` |
| "worst 50 of the S&P 500" | `--scan-worst 50` |
| "the dow over the last decade" | `--index dow --years 10` |
| "just the 20 worst, 3 year lookback" | `--years 3 --scan-worst 20` |

Known indexes are `sp500`, `nasdaq100` and `dow`; the script also accepts the obvious
aliases (`nasdaq`, `spx`, `djia`). If the user names a pond that isn't there (KOSPI, FTSE,
"all of Nasdaq"), say so plainly and offer the closest available index — do not silently
screen a different universe than the one they asked for.

`--deep-dive` is mostly a `hunt` concern — it decides how many hard hits the panel would
take, and the document reports that selection as `deep_dive_set`. Leave it at the default
unless the user says how many they'd want analysed, in which case pass it through.

## 2. Render the table

The script prints a JSON document to stdout. Read it and render, using only values from the
document — CAGRs, prices and cumulative returns are already computed:

```
S&P 500 · 5-year lookback · 503 constituents priced · worst 100 scanned

Hard hits — CAGR ≤ -20%/yr (12)

  #  Ticker    CAGR/yr   Total    Price
  1  MRNA       -30.9%   -84.2%   346.61 → 54.82
  2  CHTR       -28.0%   -80.7%   749.87 → 144.98
  …

Near-misses — worst performers that missed the bar (88, showing 10)

 13  APTV       -19.6%   -66.3%   167.66 → 56.47
  …
```

- `cagr` and `total_return` are decimal fractions per the schema: `-0.309382` renders as
  `-30.9%`. That multiplication is the only arithmetic you do. If a value looks ambiguous,
  print the raw fraction rather than guessing at a percentage.
- List **all** hard hits, however many there are. Cap the near-miss list at ~10 rows and say
  how many you're not showing; offer the rest if the user wants them.
- **Zero hard hits is a real, reportable result**, not a failure. Say so in one line ("no
  S&P 500 constituent is down 20%/yr or worse over five years — the market has been calm"),
  then show the near-misses, which is precisely what they're for.
- If `excluded` is non-empty, mention the count in one line — those are usually recent index
  additions with too little price history to annualise, which is worth knowing but not worth
  a table.
- Close by mentioning that `/templeton:hunt` runs the same screen and then interrogates the
  persona panel over `deep_dive_set` — name the count, since that is the run's cost driver.

## Failure posture

If the script exits non-zero, **surface its stderr message verbatim and stop.** Do not
retry with different flags, do not fall back to another data source, and above all do not
fill the gap yourself: no fetching prices by hand, no CAGRs from memory, no web search
standing in for the deterministic script. The script exits non-zero exactly when the numbers
would otherwise be silently wrong — Yahoo rate-limiting, a changed Wikipedia layout, an
empty price frame. Wrong numbers presented confidently are the one failure mode this tool
exists to avoid.

Offering to try again in a minute is fine. Improvising a table is not.
