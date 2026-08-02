---
name: hunt
description: Run the full templeton contrarian hunt — screen an index for multi-year wrecks, then interrogate each deep-dive candidate with a four-persona adversarial panel and a judge, producing a dated HTML report. Use when the user explicitly asks for a contrarian stock hunt or full persona analysis.
disable-model-invocation: true
---

# templeton:hunt — the full pipeline

Screen → panel → judge → report, in one uninterrupted run. You are the orchestrator: you
run scripts, spawn agents and move JSON between them. **You analyse nothing yourself.** No
CAGR you computed, no ticker you remembered, no persona case you wrote in a subagent's
place. Every number comes from the screen script and every argument from an agent.

Accepts natural language, not flags: "nasdaq, 3 years, analyze the 5 worst", "be thorough".
Bare invocation uses the defaults: S&P 500, 5-year lookback, scan the worst 100, deep-dive
the worst 10.

**Run the whole pipeline without stopping to ask.** The user asked for a hunt; they do not
want to be asked whether to proceed after the screen, before the panel, or before writing
the report. State what you are about to do and do it. The only things that stop a run are
the failures named under Failure posture.

## 1. Translate the request, and set the run up

Resolve the plugin root from this skill file's own directory (the scripts live in
`scripts/`, two levels up) — do not guess an absolute path. Then fix the run's date and
directory once, so the screen output, the report filename and the history entry all agree:

```
date +%F                                  # e.g. 2026-07-31 — call this <date>
mkdir -p .templeton/runs/<date>
```

`.templeton/runs/<date>/` is the run's scratch directory, relative to the user's working
directory. It holds the raw screen and agent output; the report and history are the
deliverables.

Map what the user said onto the screen's descriptive long flags — `--index`, `--years`,
`--scan-worst`, `--deep-dive`. Never show them the flags. Bare invocation needs none of
them. "Nasdaq, 3 years, analyze the 5 worst" becomes `--index nasdaq100 --years 3
--deep-dive 5`. "The dow over the last decade" becomes `--index dow --years 10`. "Be
thorough" means widen deliberately — `--scan-worst 200 --deep-dive 20` — and say what you
widened it to, because it is the user's money: K is the run's cost driver.

Known indexes are `sp500`, `nasdaq100` and `dow`, plus the obvious aliases. If the user
names a pond that isn't there (KOSPI, FTSE, "all of Nasdaq"), say so and offer the closest
available index rather than silently hunting somewhere else.

## 2. Run the screen

```
uv run --script <plugin root>/scripts/screen.py [flags] \
    --output .templeton/runs/<date>/candidates.json
```

The candidates document holds every scanned ticker and the renderer reads it from disk, so
do not pull the whole thing into context. Read the run's shape and the deep-dive set's own
numbers — everything you need from it, and nothing you don't:

```
uv run --no-project python -c "
import json
d = json.load(open('.templeton/runs/<date>/candidates.json'))
picked = set(d['deep_dive_set'])
print(json.dumps({**{k: d[k] for k in ('parameters', 'index_label', 'price_source', 'deep_dive_set', 'summary')},
                  'deep_dive_candidates': [c for c in d['candidates'] if c['ticker'] in picked]}, indent=2))"
```

`--no-project` matters: without it, `uv` adopts whatever project the user is standing in and
leaves a `.venv` behind. A screener does not get to touch their environment.

`deep_dive_set` is the panel's work list — the K worst hard hits, already selected by the
screen. **Take it exactly as given.** Do not add a near-miss to round it out, do not drop
one you find uninteresting, do not reorder it by intuition. `deep_dive_candidates` carries
each of those tickers' `cagr` and `hard_hit` as the screen computed them, which is where
step 5 gets them; keep this output to hand rather than re-reading the file per stock.

Then state the cost ceiling before spending anything, in one line:

> 12 hard hits, deep-diving the worst 10 — 10 stocks × (4 personas + 1 judge) = 50 agents.

## 3. Zero hard hits: report it, don't force a panel

An empty `deep_dive_set` is a real result, not a failure. Nothing in the scan set cleared
the bar, so there is nothing to interrogate and the panel must not run — a hunt that
analyses near-misses has quietly moved the user's threshold for them.

Write an explicitly empty verdicts document — named so it is never mistaken for the
`verdicts.json` history at the repo root — and go straight to step 6:

```
.templeton/runs/<date>/no-hard-hits.json   ->   {"stocks": []}
```

The report renders the near-miss table and says plainly that no stock met the bar. Tell the
user the same in one line ("no S&P 500 constituent is down 20%/yr or worse over five years
— the market has been calm"), and that no agents were spent.

## 4. The panel — four personas per stock, in parallel

Work through `deep_dive_set` a stock at a time. For each ticker, spawn **all four personas
in a single message** so they research concurrently: `forensic-accountant`, `moat-analyst`,
`short-seller`, `contrarian` (the plugin's agents; the Task tool may expose them namespaced
as `templeton:forensic-accountant` and so on — use whichever name it offers).

Each one gets the ticker and nothing more. Do not brief them, do not pass them the screen's
CAGR as context to explain, and above all do not pass them another persona's findings — the
panel's value is four independent reads. The agent definitions carry their own instructions
and output contracts; adding your own framing only contaminates them.

With a large K you may overlap two stocks' panels in one message (eight agents) to save
wall-clock time. Do not go beyond that: more parallel web-searching agents than that
degrade into rate-limited retries, and their output all has to land in your context.

As each stock's four verdicts come back, write them to disk before moving on:

```
.templeton/runs/<date>/<TICKER>-panel.json   ->   [ <the four persona verdicts, verbatim> ]
```

Verbatim means verbatim: the JSON object each agent returned, unedited. You are not
summarising, tidying prose, or trimming evidence.

**If a persona returns something that is not one parseable JSON object,** re-invoke that one
persona on that one ticker, once. If the second attempt is also unusable, drop that stock
from the run, carry on with the rest, and name the dropped stock and the persona that failed
in your closing summary — the report can only show it among the hard hits no panel reached,
which does not say why. Never write a persona verdict yourself to fill the hole: a report
with a fabricated panel seat is worse than a report with nine stocks.

## 5. The judge — once per stock, after its panel

With the panel file written, spawn the `judge` agent for that ticker and hand it the path:

> Judge WOLF. The four panel verdicts are in `.templeton/runs/2026-07-31/WOLF-panel.json`.

Nothing else. The judge has no web access by design and reads only that file; it does not
need your view of the panel and must not be given one.

Then assemble the stock's record, taking `cagr` and `hard_hit` from that ticker's entry in
the `deep_dive_candidates` you read in step 2 — not from anywhere else, and never rounded:

```
.templeton/runs/<date>/<TICKER>.json:
{
  "ticker": "WOLF",
  "cagr": -0.412339,
  "hard_hit": true,
  "panel": [ <the four persona verdicts> ],
  "judge": { <the judge's verdict> }
}
```

Check the record against the contract before you accept it — these are the things the
renderer will refuse at the end of the run, when every agent has already been paid for, so
catching them here is worth the thirty seconds:

- If the accountant returned `DIES`, the judge's `verdict` must be `PERMANENT` and
  `accountant_veto_applied` must be `true`. If it isn't, the veto did not fire.
- `temporary_gates` must be present with all five booleans. `accountant_survives` must match
  the accountant's stance and `moat_intact` must match the moat analyst's — those two are read
  off the panel, not decided by the judge.
- A `TEMPORARY` verdict needs all five gates `true`, and its `confidence` cannot exceed the
  lower of the moat analyst's and the contrarian's. An `UNCLEAR` caps at `medium`.
- A judge at `high` confidence over any persona at `low` confidence is refused, as is a
  persona at `high` confidence with fewer than three evidence entries.

Any of these means **re-invoke that one agent once** — the judge for a verdict-level problem,
the persona for its own inflated confidence — on the same inputs.

**If it still comes back wrong, drop that stock**: leave its `<TICKER>-panel.json` and the
judge's output in the run directory for inspection, do not write a `<TICKER>.json` for it,
and name the stock and what the judge did in your closing summary. It will appear in the
report among the hard hits no panel reached, which does not say why — your summary is the
only place that does, so be specific there.

Do not edit the judge's verdict into compliance. A hand-corrected verdict is
indistinguishable in `verdicts.json` from one the judge actually reached, and that history
is the thing the whole tool exists to keep honest. The renderer refuses such a record for
the same reason, so a stock kept this way would fail the run at its last step, after every
agent has already been paid for.

## 6. Render the report and append the history

One `--verdicts` per stock file — the renderer merges them, sorts worst-first, validates
every record and writes both artifacts:

```
uv run --script <plugin root>/scripts/render_report.py \
    --candidates .templeton/runs/<date>/candidates.json \
    --verdicts .templeton/runs/<date>/WOLF.json \
    --verdicts .templeton/runs/<date>/ENPH.json \
    --run-date <date>
```

A calm-market run passes the one empty document from step 3 instead
(`--verdicts .templeton/runs/<date>/no-hard-hits.json`) and is otherwise identical.

Defaults put the report at `reports/<date>-hunt.html` and append the run to
`verdicts.json`, both relative to the user's working directory — where their git history
is, which is the point of writing them. A second hunt on the same date replaces that day's
HTML and appends a second entry to the history; mention it if it happens.

If the renderer exits non-zero it names the stock and the field it rejected, and writes
nothing. That is a real contract violation in the record you assembled — fix the offending
`<TICKER>.json` (usually a persona verdict that came back short) and render again. Do not
hand-write the HTML, do not disable the history, and do not delete the stock to make the
error go away without saying that you did.

What it refuses, so you can recognise the message: a panel that is not exactly the four
personas with one seat each; evidence whose `source_url` is not a retrieved http(s)
address; a stock whose `cagr` or `hard_hit` disagrees with that ticker's row in the
candidates document, or that is missing from it entirely; a `DIES` accountant whose
judge did not return `PERMANENT` with `accountant_veto_applied: true`; and every item in the
step-5 list above — a missing or malformed gate set, a gate asserted against the panel, a
`TEMPORARY` with a gate unmet or above its confidence cap, a `high`-confidence judge over a
`low`-confidence seat, a `high`-confidence persona on one or two citations. Every one of these
means the record misdescribes what the panel actually produced or how well it supported it.

## 7. Tell the user what happened

Close with the same summary the report opens with — ticker, CAGR, verdict, confidence,
one-line thesis, worst first — then the paths to the report and `verdicts.json`. Both are
written to be committed; that is what makes verdicts diffable across runs. Say where they
landed and leave the committing to the user unless they ask.

CAGRs read as percentages in chat, from the fractions in `deep_dive_candidates`
(`-0.412339` is `-41.2%`). The report is the authority on formatting — if a figure of yours
disagrees with it, the report is right and you have made an arithmetic slip.

**A `TEMPORARY` is not a buy call, and your summary is where it most easily turns into one.**
Report it as what it is: the panel found the decline recoverable and found a discount to
normalised value in the record on this date. Say the price the finding rests on, because a
verdict quoted without it reads as a green light. Do not add a target, a sizing view, a "worth
a look", or an ordering by attractiveness.

**A run with no `TEMPORARY` in it is a normal result and often the correct one.** `TEMPORARY`
says the market is wrong about a business it has had years to price; the panel is built to
concede that rarely, and a hunt that returns ten `UNCLEAR`s has told the user something true
about how much four analysts could establish from public sources. Report it flatly. Do not
rank the `UNCLEAR`s by which felt closest, do not point at the one that "nearly" cleared the
gates, and do not soften a `PERMANENT` because the panel liked the business. If the user wants
the near-thing, they will ask.

Note anything the reader would want to know before trusting the run: a stock dropped for a
failed persona, hard hits beyond K that no panel reached (the report lists them), a large
`excluded` count from the screen, a veto that carried a verdict alone, or a verdict that turned
on a single gate. One line each. Do not add investment advice, a recommendation, or a
favourite — the verdicts are the output.

## Failure posture

**If the screen exits non-zero, surface its stderr verbatim and stop the run.** No retry
with different flags, no second data source, and above all nothing improvised in its place:
no prices fetched by hand, no CAGRs from memory, no web search standing in for the
deterministic script. The script fails exactly when the numbers would otherwise be
silently wrong — Yahoo rate-limiting, a changed Wikipedia layout, an empty price frame. The
panel is worthless downstream of wrong numbers, so there is nothing to salvage by
continuing. Offering to try again in a minute is fine.

If an agent fails, follow step 4 or 5: one retry, then be honest about the gap. A hunt that
reports nine stocks and says which tenth it dropped is a good run. A hunt that fills a hole
with your own analysis is a broken tool, because the report looks exactly like a real one.
