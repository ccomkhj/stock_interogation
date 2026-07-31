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
  would have nothing to synthesize and `UNCLEAR` would become the default rather than a
  finding.
- **The accountant's stance is `SURVIVES`/`DIES`, not a lean.** It answers a different
  question — solvency, not impairment — and it is the only stance wired to a veto.

`DIES` at any confidence forces the judge's verdict to `PERMANENT`. A great business that
runs out of money before the cycle turns is not temporarily impaired.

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
  "accountant_veto_applied": true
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
