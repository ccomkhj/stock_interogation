# Verdict schema (pinned)

Single source of truth for the shapes that cross stage boundaries in a hunt. Pinned **before**
tickets 03 (renderer) and 04 (persona panel) so they can be built in parallel without
inventing two incompatible vocabularies.

Binding on:

- **04 — persona panel + judge** — the agents must emit exactly these shapes.
- **03 — report renderer + verdicts history** — the renderer and its fixtures must consume
  exactly these shapes.
- **05 — hunt pipeline** — passes panel output to the renderer unchanged.

Changing anything here means changing both sides at once. Additive fields are safe; renaming
or re-typing a field is not.

## Fixed enums

| Enum | Values | Used by |
| --- | --- | --- |
| Verdict | `TEMPORARY` \| `PERMANENT` \| `UNCLEAR` | judge only |
| Persona lean | `TEMPORARY` \| `PERMANENT` | moat-analyst, short-seller, contrarian |
| Survival | `SURVIVES` \| `DIES` | forensic-accountant only |
| Confidence | `low` \| `medium` \| `high` | every persona and the judge |

Two deliberate asymmetries:

- **Only the judge may say `UNCLEAR`.** A persona that genuinely can't tell says so through
  `confidence: "low"`, not through a third stance value. If personas could abstain, the judge
  would have nothing to synthesize and every hard call would land in `UNCLEAR` by default
  rather than by finding.
- **The accountant's stance is `SURVIVES`/`DIES`, not a lean.** It answers a different
  question — solvency, not impairment — and it is the only stance wired to a veto.

`DIES` at any confidence forces the judge's verdict to `PERMANENT`. A great business that
runs out of money before the cycle turns is not temporarily impaired.

## Standard of proof

The three verdicts are not symmetric, and nothing else in this document makes sense until
that is stated.

**The null hypothesis is that a multi-year decline is the market pricing real information.**
A stock down 20%/yr for five years has been sold by people who read the filings. The
prior is that they were right.

- `TEMPORARY` is the claim that has to be **proven**. It says the market is wrong about a
  business it has had years to price, which is a rare event — the whole point of the tool is
  to find the few that are, not to nominate the plausible many.
- `PERMANENT` is the claim that impairment has been **shown**: a named mechanism, evidenced.
- `UNCLEAR` is the honest resting place when neither was established. It is not a failure of
  nerve and not a rare escape hatch; on a thin record it is the correct answer, and a hunt
  that returns mostly `UNCLEAR` has told the reader something true about how much the panel
  could actually establish.

The practical consequence, applied by the judge and enforced by the renderer: **absence of
evidence of impairment is not evidence of cyclicality.** A panel that searched and found no
smoking gun has produced an `UNCLEAR`, not a `TEMPORARY`. `TEMPORARY` needs affirmative
evidence that earnings power survives and a mechanism by which it returns.

### The five gates on `TEMPORARY`

Necessary, not sufficient. All five must hold before the judge may return `TEMPORARY`; the
judge may still decline on the merits with all five passing.

| Gate | Holds when | Checked by |
| --- | --- | --- |
| `accountant_survives` | the `forensic-accountant` returned `SURVIVES` | renderer, against the panel |
| `moat_intact` | the `moat-analyst` returned `TEMPORARY` | renderer, against the panel |
| `catalyst_named` | some persona's evidence names a specific recovery mechanism and a rough clock | judge |
| `bear_case_answered` | the `short-seller`'s single strongest claim is met by evidence, not merely outweighed | judge |
| `margin_of_safety` | the evidence puts a figure on normalised earnings power and today's price is a material discount to it | judge |

The first two are the panel's two unassigned seats — solvency and business quality. Neither
argues a brief, so neither can be dismissed as playing a part, and a `TEMPORARY` verdict over
the objection of either is the judge substituting its own read for the panel's straight
answers. The renderer derives both from the panel itself, so a judge cannot pass a gate the
panel contradicts.

The last three are judgement, recorded as booleans so the report can show which one a stock
failed. `catalyst_named` is what stops "cheap and hated" from becoming a thesis: a stock down
70% can fall another 70%, and a recovery with no mechanism is a hope. `bear_case_answered`
stops the judge from clearing the bear case by outweighing it with unrelated positives.

`margin_of_safety` exists because the other four are all statements about the *business*, and
a reader acts on the *shares*. A business can be solvent, structurally intact, visibly
recovering on a dated catalyst, and still a bad purchase because all of that is in the price
already. Templeton bought at maximum pessimism *at a price*; a hunt that skips the price test
answers a question nobody is trading on. The gate needs a figure — normalised earnings power
or asset value, and today's price against it — from the record's evidence. It is not passed by
cheapness against the company's own history, by the size of the drawdown, or by a multiple
lower than a peer's. A sound business fully valued is an `UNCLEAR`, not a `TEMPORARY`.

The `contrarian` owns the estimate: its brief now requires the number and the discount. The
`short-seller` is the adversarial check on it, and is asked whether the price already discounts
its own bear case — a bear case fully in the price is a reason to buy, not to avoid.

A failed gate does not mean `PERMANENT`. It means `TEMPORARY` is unavailable, and the judge
chooses between `PERMANENT` (impairment shown) and `UNCLEAR` (not shown either way) — and a
stock that failed only `margin_of_safety` is the specific `UNCLEAR` worth re-running after a
further fall, which is what makes the per-gate record worth keeping.

**None of this makes `TEMPORARY` a recommendation.** It is the panel's finding that the
decline looks recoverable and that the record showed a discount at the time of the run. It
carries no view on position size, on what else the reader owns, or on what the shares do next.

## Confidence, by rubric

Confidence is not a feeling about the argument. It is a statement about the record behind
it, and it is assigned by the ladder below — the same one for all five agents, so a `medium`
from the accountant means the same thing as a `medium` from the contrarian and the judge can
compare them.

Three definitions do the work:

- **Load-bearing claim** — one whose removal would change the stance. A claim that merely
  colours the argument is not load-bearing and does not constrain confidence.
- **Primary source** — the issuer's own filed or published disclosure, or an official record:
  SEC EDGAR, the company's own investor-relations domain, an exchange or regulator notice, a
  court docket, a central bank or statistics-agency series, a transcript of the company's own
  call. Everything else is **secondary**, however reputable the outlet — news, brokers,
  aggregators, screeners, sell-side notes, blogs.
- **Stale** — an `as_of` older than roughly two quarters (250 days). **Current** means within
  roughly one reported quarter (120 days).

Take the highest level whose conditions *all* hold:

| Level | Conditions |
| --- | --- |
| `high` | every load-bearing claim has an evidence entry; at least 3 entries, of which at least 2 are primary; no load-bearing figure is stale; and you named the strongest contradicting evidence you found and said why it does not move you |
| `medium` | every load-bearing claim has an evidence entry; at least 2 entries, of which at least 1 is primary; no load-bearing figure is stale; contradicting evidence acknowledged |
| `low` | anything else |

Then apply the caps. They only ever lower, and they override the ladder:

- A load-bearing claim with no source → `low`.
- A stance resting on the *absence* of contrary evidence rather than on evidence → `low`.
- A number you needed, could not find, and reasoned around → `low`.
- Confidence is bounded by the weakest load-bearing link, never raised by the number of
  agreeable sources.

The judge has no evidence of its own, so its rubric is derived from the panel:

| Level | Conditions |
| --- | --- |
| `high` | no seat at `low`; at least two seats at `high`; the three leans unanimous, or the veto fired with the accountant at `high` |
| `medium` | at most one seat at `low`, and the argument carrying the verdict comes from a seat at `medium` or better |
| `low` | anything else |

Judge caps:

- A `TEMPORARY` verdict cannot exceed the lower of the `moat-analyst`'s and the
  `contrarian`'s confidence — both must be right for the buy case to exist, so the weaker of
  the two bounds it.
- An `UNCLEAR` verdict caps at `medium`.
- A missing or malformed persona verdict caps at `low`.

The renderer enforces the mechanically checkable parts: a persona at `high` with fewer than
three evidence entries, a judge at `high` over a seat at `low`, a `TEMPORARY` above its cap,
and an `UNCLEAR` above `medium` are all refused. The rest is on the agents, and it is
rendered in full so a reader can audit it.

## Persona verdict

What each of the four panel agents returns. Identical field names across all four so the
judge compares like with like.

```json
{
  "persona": "forensic-accountant",
  "stance": "DIES",
  "confidence": "high",
  "thesis": "Covenant test in Q3 with no refinancing path; equity is the residual claim on a shrinking asset base.",
  "case": "Prose argument, several paragraphs. Shown verbatim in the report's per-stock section, so it must stand alone as an argument a reader can audit.",
  "evidence": [
    {
      "claim": "Net debt of $4.1bn against trailing EBITDA of $0.3bn.",
      "source_url": "https://www.sec.gov/Archives/edgar/data/...",
      "source_title": "10-Q, quarter ended 2026-03-31",
      "as_of": "2026-05-12"
    }
  ]
}
```

- `persona` — one of `forensic-accountant`, `moat-analyst`, `short-seller`, `contrarian`.
- `stance` — Survival enum for the accountant, Persona-lean enum for the other three.
- `thesis` — one sentence. The report shows it as the persona's headline.
- `case` — the argument. Prose, not bullets; the report renders it as the persona's section.
- `evidence` — at least one entry, each with a real `source_url` (this panel is web-search
  based; a claim with no source is not evidence). `as_of` is the date the source describes,
  which is how a reader spots that a "current" figure is two quarters stale.

**The steelman personas still report where they actually land.** `short-seller` builds the
strongest permanent-impairment case it can and `contrarian` builds the strongest
maximum-pessimism buy case — but each then reports its honest `stance`. A steelman conceding
against its own brief (the contrarian landing on `PERMANENT`, or the short-seller on
`TEMPORARY`) is the highest-signal output the panel can produce, and the judge is instructed
to weight it accordingly. That only works if these two fields stay honest rather than
becoming a formality.

## Judge verdict

```json
{
  "verdict": "PERMANENT",
  "confidence": "medium",
  "thesis": "Structurally sound niche, but the balance sheet does not survive to see the recovery.",
  "rationale": "Prose: how the panel was weighed, which persona carried the argument, what would change the verdict.",
  "dissent": "Prose: minority positions preserved rather than averaged away. Empty string if the panel was unanimous.",
  "accountant_veto_applied": true,
  "temporary_gates": {
    "accountant_survives": false,
    "moat_intact": true,
    "catalyst_named": false,
    "bear_case_answered": false,
    "margin_of_safety": false
  }
}
```

- `thesis` — one sentence; this is the one-line thesis in the report's summary table.
- `dissent` — an empty string means genuine unanimity, not "I didn't bother". A judge that
  never records dissent has stopped reading the panel.
- `accountant_veto_applied` — `true` exactly when the accountant returned `DIES`, which is
  also exactly when `verdict` is forced to `PERMANENT`. A boolean rather than prose so the
  veto is observably applied (ticket 04's acceptance criterion) and the report can badge it.
  The judge applies the veto *before* weighing the panel, so it never evaluates the
  counterfactual "would I have reached `PERMANENT` anyway" — the flag records that the rule
  fired, not that it changed the outcome. To keep that distinction visible, the judge is
  required to state in `rationale` whether the rest of the panel independently pointed to
  `PERMANENT` or whether the veto is carrying the verdict alone.
- `temporary_gates` — the five booleans from "The five gates on `TEMPORARY`" above, always
  present and always all five keys, whatever the verdict. On a `TEMPORARY` verdict they are
  the judge asserting the bar was cleared, and the renderer refuses the record unless all
  five are `true`. On the other two verdicts they are the more useful half: they say *which*
  test the stock failed, which is what a reader re-running the hunt in six months wants to
  know. `accountant_survives` and `moat_intact` are derived from the panel and checked
  against it, so they cannot be asserted over the personas that own them.

## Per-stock record

One deep-dived stock: its screen numbers, its panel, its verdict. This is what the renderer
takes and what `verdicts.json` stores.

```json
{
  "ticker": "XYZ",
  "cagr": -0.312,
  "hard_hit": true,
  "panel": [
    { "persona": "forensic-accountant" },
    { "persona": "moat-analyst" },
    { "persona": "short-seller" },
    { "persona": "contrarian" }
  ],
  "judge": {}
}
```

`panel` holds four persona verdicts (abbreviated above) in that order. `judge` holds one
judge verdict.

A hunt writes one such record per stock, as a file of its own, the moment that stock's judge
returns — so the panel's output reaches the renderer verbatim without the orchestrator
holding ten stocks' prose to assemble at the end, and a run that dies mid-panel leaves the
stocks it finished on disk. The renderer therefore takes `--verdicts` once per file and
accepts any of three shapes in each: a lone record, a bare array of records, or an object
with a `stocks` array. One ticker may appear in only one record per run; the same ticker
twice means two panels were merged, and the renderer refuses it.

**`cagr` is a decimal fraction per year, not a percentage.** `-0.20` is the -20%/yr hard-hit
threshold. Formatting to `-20.0%` is the renderer's job and happens nowhere else. Every
stage that touches this number uses the fraction.

## `verdicts.json`

Append-only run history at the repo root.

```json
{
  "runs": [
    {
      "run_date": "2026-07-31",
      "parameters": { "index": "sp500", "years": 5, "scan_worst": 100, "deep_dive": 10 },
      "stocks": []
    }
  ]
}
```

- A top-level object with a `runs` array, not a bare array, so a future field can be added
  without breaking every reader.
- **Append-only means prior run records are never modified or removed.** Writing does require
  reading and rewriting the file (that is unavoidable with a JSON array), so the rule is about
  content, not bytes: existing entries must survive a write byte-identical. Pretty-print with
  two-space indent and stable key order so a new run shows up in `git diff` as added lines
  only — the whole point is diffing verdicts across runs.
- `stocks` holds per-stock records for the deep-dive set only. Near-misses were never
  analyzed, so they belong to the run's report, not its verdict history.
- Runs recorded before `temporary_gates` existed do not carry it, and are left exactly as
  they are. Validation applies to the records a run submits, never to history already on
  disk — rewriting a past verdict to match a newer contract would destroy the one thing this
  file is for.

## Minimum contract from the screen (ticket 02)

Ticket 02 owns the candidates document and may add whatever fields it needs. The renderer
depends on exactly these, for both the scan set and the near-miss table:

| Field | Type | Notes |
| --- | --- | --- |
| `ticker` | string | as the price source spells it |
| `cagr` | number | decimal fraction per year, as above |
| `hard_hit` | boolean | `cagr <= -0.20`, computed once by the screen so no other stage re-derives the threshold |

Plus the run parameters (`index`, `years`, `scan_worst`, `deep_dive`) that flow into
`verdicts.json` and the report header.
