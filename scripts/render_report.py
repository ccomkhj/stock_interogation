#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Render a templeton hunt to a dated HTML report and append it to the run history.

Consumes two documents whose shapes are pinned in docs/verdict-schema.md:

  --candidates  the screen's candidates document (run parameters plus every scanned
                ticker with its CAGR and hard_hit flag)
  --verdicts    the panel's per-stock records for the deep-dive set; repeatable, and
                each file may hold one record, an array of them, or {"stocks": [...]},
                so a hunt can write one file per stock as its judge returns

and writes reports/YYYY-MM-DD-hunt.html plus an appended entry in verdicts.json. All
report structure lives in templates/report.html; this script only decides what goes
where. Percent formatting of CAGR happens here and nowhere else -- every other stage
carries the decimal fraction.

Bad input is refused loudly rather than rendered into a plausible-looking report: an
unknown verdict, a short panel or evidence without a source URL exits non-zero with a
message naming the stock, and nothing is written.

The same posture covers the standard of proof, because TEMPORARY is the verdict a reader
acts on. A TEMPORARY whose own gates were not met, one confident past the panel it rests
on, or a persona claiming high confidence on a citation or two are all refused here -- they
misdescribe their own support, and in verdicts.json they would be indistinguishable from
the verdicts that earned it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "report.html"
# Only for labelling the tables when the screen didn't say; the screen owns the real bar.
FALLBACK_HARD_HIT_THRESHOLD = -0.20

VERDICTS = ("TEMPORARY", "PERMANENT", "UNCLEAR")
CONFIDENCES = ("low", "medium", "high")
CONFIDENCE_RANK = {name: rank for rank, name in enumerate(CONFIDENCES)}
# The five gates on TEMPORARY, in the order the report shows them. The first two are derived
# from the panel's two unassigned seats and checked against it; the last three are the judge's.
# margin_of_safety is last because it is the one about the shares rather than the business:
# the other four can all hold on a company whose recovery is already in the price.
TEMPORARY_GATES = (
    "accountant_survives",
    "moat_intact",
    "catalyst_named",
    "bear_case_answered",
    "margin_of_safety",
)
GATE_LABELS = {
    "accountant_survives": "the accountant returned SURVIVES",
    "moat_intact": "the moat analyst returned TEMPORARY",
    "catalyst_named": "a recovery mechanism is named and dated in the evidence",
    "bear_case_answered": "the short-seller's strongest claim is answered by evidence",
    "margin_of_safety": "today's price is a figured discount to normalised value",
}
# A persona claiming `high` asserts a countable record: see "Confidence, by rubric" in
# docs/verdict-schema.md. Only the count is checked here -- whether a source is primary is the
# agent's own call, and is rendered for the reader rather than adjudicated.
HIGH_CONFIDENCE_EVIDENCE = 3
PERSONA_STANCES = {
    "forensic-accountant": ("SURVIVES", "DIES"),
    "moat-analyst": ("TEMPORARY", "PERMANENT"),
    "short-seller": ("TEMPORARY", "PERMANENT"),
    "contrarian": ("TEMPORARY", "PERMANENT"),
}
PARAMETER_KEYS = ("index", "years", "scan_worst", "deep_dive")

FRAGMENT_PATTERN = re.compile(
    r"[ \t]*<!-- BEGIN (?P<name>[a-z_]+) -->\n(?P<body>.*?)[ \t]*<!-- END (?P=name) -->\n?",
    re.DOTALL,
)
PLACEHOLDER_PATTERN = re.compile(r"\{\{([a-z_]+)\}\}")


class RenderError(Exception):
    """Anything that should stop the run with a human-readable message."""


# --- template ---------------------------------------------------------------


class Template:
    """The bundled report template: a page skeleton plus named repeatable fragments.

    Placeholders are `{{name}}`. Values are HTML-escaped unless the placeholder name
    ends in `_html`, which marks a slot for already-rendered markup.
    """

    def __init__(self, text: str) -> None:
        self.fragments = {
            match["name"]: match["body"] for match in FRAGMENT_PATTERN.finditer(text)
        }
        # The page is what is left once the fragments are lifted out, up to </html> --
        # the template's trailing commentary about the fragments is not part of it.
        page = FRAGMENT_PATTERN.sub("", text)
        end = page.rfind("</html>")
        if end == -1:
            raise RenderError("the report template has no closing </html>")
        self.page = page[: end + len("</html>")] + "\n"

    @classmethod
    def load(cls, path: Path) -> "Template":
        try:
            return cls(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise RenderError(f"cannot read the report template at {path}: {error}") from error

    def fill(self, fragment: str, **values: Any) -> str:
        return self._substitute(self.fragments[fragment], values, fragment)

    def render_page(self, **values: Any) -> str:
        return self._substitute(self.page, values, "page")

    @staticmethod
    def _substitute(text: str, values: dict[str, Any], where: str) -> str:
        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in values:
                raise RenderError(f"template {where} wants {{{{{name}}}}}, which the renderer did not supply")
            value = values[name]
            return str(value) if name.endswith("_html") else html.escape(str(value))

        return PLACEHOLDER_PATTERN.sub(replace, text)


def prose(text: str) -> str:
    """Persona and judge prose as escaped paragraphs, blank lines kept as breaks."""
    paragraphs = [block.strip() for block in re.split(r"\n\s*\n", text.strip()) if block.strip()]
    return "\n  ".join(
        "<p>" + "<br>".join(html.escape(line.strip()) for line in block.splitlines()) + "</p>"
        for block in paragraphs
    )


def percent(fraction: float) -> str:
    """A CAGR fraction as the percentage a reader expects. The only such formatting."""
    return f"{fraction * 100:.1f}%"


# --- input ------------------------------------------------------------------


def load_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RenderError(f"{label} file not found: {path}") from None
    except OSError as error:
        raise RenderError(f"cannot read the {label} file {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise RenderError(f"the {label} file {path} is not valid JSON: {error}") from error


def read_candidates(document: Any) -> dict[str, Any]:
    """The screen's document, reduced to the three things the report needs from it."""
    if not isinstance(document, dict) or not isinstance(document.get("candidates"), list):
        raise RenderError(
            "the candidates document must be an object with a 'candidates' array "
            "(see 'Minimum contract from the screen' in docs/verdict-schema.md)"
        )

    candidates = document["candidates"]
    for position, candidate in enumerate(candidates):
        where = f"candidates[{position}]"
        require_fields(candidate, ("ticker", "cagr", "hard_hit"), where)
        require_number(candidate["cagr"], f"{where}.cagr")
        if not isinstance(candidate["hard_hit"], bool):
            raise RenderError(f"{where}.hard_hit must be true or false")

    parameters = document.get("parameters")
    if not isinstance(parameters, dict):
        raise RenderError("the candidates document must carry a 'parameters' object")
    missing = [key for key in PARAMETER_KEYS if key not in parameters]
    if missing:
        raise RenderError(f"the candidates document's parameters are missing {', '.join(missing)}")

    # The screen owns the hard-hit bar and states it; the renderer only labels the tables
    # with it, and falls back to the spec's -20%/yr for a document that predates the field.
    threshold = document.get("hard_hit_threshold", FALLBACK_HARD_HIT_THRESHOLD)
    require_number(threshold, "the candidates document's hard_hit_threshold")

    return {"parameters": parameters, "candidates": candidates, "hard_hit_threshold": threshold}


def read_verdict_files(paths: list[Path]) -> list[dict[str, Any]]:
    """Every deep-dive record across the verdicts files, each ticker at most once.

    A hunt writes one file per stock as that stock's judge returns, so the same ticker
    twice means two panels were merged into one report -- a pipeline bug that would
    otherwise render as a stock appearing in the report with two different verdicts.
    """
    by_ticker: dict[str, dict[str, Any]] = {}
    for path in paths:
        for stock in read_verdicts(path):
            ticker = stock["ticker"]
            if ticker in by_ticker:
                raise RenderError(
                    f"{ticker} appears in more than one verdicts record (last seen in "
                    f"{path.name}) -- each deep-dived stock belongs to exactly one panel"
                )
            by_ticker[ticker] = stock
    return list(by_ticker.values())


def read_verdicts(path: Path) -> list[dict[str, Any]]:
    """One verdicts file's per-stock records.

    Three shapes, because a hunt writes one file per stock while a hand-assembled run
    (and every fixture) holds them together: a lone record, a bare array of them, or an
    object with a 'stocks' array.
    """
    document = load_json(path, "verdicts")
    if isinstance(document, dict):
        stocks = document["stocks"] if "stocks" in document else [document]
    else:
        stocks = document
    if not isinstance(stocks, list):
        raise RenderError(
            f"{path.name} must be one per-stock record, an array of them, "
            "or an object with a 'stocks' array"
        )

    for position, stock in enumerate(stocks):
        validate_stock(stock, f"{path.name} stock[{position}]")
    return stocks


def validate_stock(stock: Any, where: str) -> None:
    require_fields(stock, ("ticker", "cagr", "hard_hit", "panel", "judge"), where)
    ticker = stock["ticker"]
    require_number(stock["cagr"], f"{ticker}.cagr")
    if not isinstance(stock["hard_hit"], bool):
        raise RenderError(f"{ticker}.hard_hit must be true or false")

    panel = stock["panel"]
    if not isinstance(panel, list):
        raise RenderError(f"{ticker}: 'panel' must be an array of four persona verdicts")
    seen = [entry.get("persona") if isinstance(entry, dict) else None for entry in panel]
    missing = [persona for persona in PERSONA_STANCES if persona not in seen]
    if missing:
        raise RenderError(f"{ticker}: panel is missing {', '.join(missing)}")
    # Four seats, each filled once. A duplicated seat is two reads of one persona weighed
    # as though they were two personas; an extra seat is a voice the schema does not know.
    repeated = sorted({name for name in seen if seen.count(name) > 1})
    if repeated:
        raise RenderError(f"{ticker}: panel has {', '.join(repeated)} more than once -- one seat per persona")
    intruders = sorted({str(name) for name in seen if name not in PERSONA_STANCES})
    if intruders:
        raise RenderError(
            f"{ticker}: panel has an extra seat for {', '.join(intruders)} -- "
            f"the panel is {', '.join(PERSONA_STANCES)} and nobody else"
        )
    if len(panel) != len(PERSONA_STANCES):
        raise RenderError(
            f"{ticker}: panel has {len(panel)} seats -- expected exactly "
            f"{len(PERSONA_STANCES)} ({', '.join(PERSONA_STANCES)})"
        )

    for entry in panel:
        validate_persona(entry, ticker)
    validate_judge(stock["judge"], ticker, panel)


def validate_persona(persona: Any, ticker: str) -> None:
    require_fields(persona, ("persona", "stance", "confidence", "thesis", "case", "evidence"), f"{ticker}: persona verdict")
    name = persona["persona"]
    if name not in PERSONA_STANCES:
        raise RenderError(f"{ticker}: unknown persona {name!r} -- expected one of {', '.join(PERSONA_STANCES)}")

    allowed = PERSONA_STANCES[name]
    if persona["stance"] not in allowed:
        raise RenderError(f"{ticker}: {name} returned stance {persona['stance']!r} -- expected {' or '.join(allowed)}")
    require_confidence(persona["confidence"], f"{ticker}: {name}")

    evidence = persona["evidence"]
    if not isinstance(evidence, list) or not evidence:
        raise RenderError(f"{ticker}: {name} returned no evidence -- a claim with no source is not evidence")
    for item in evidence:
        require_fields(item, ("claim", "source_url", "source_title", "as_of"), f"{ticker}: {name} evidence")
        require_source_url(item["source_url"], f"{ticker}: {name} evidence")

    # `high` is defined by the record, not by conviction, and the count is the part of that
    # definition a script can check. A persona at high confidence on one citation is what the
    # rubric exists to prevent, and the judge weighs these levels against each other -- so an
    # inflated one does not merely overstate a section, it moves the verdict.
    if persona["confidence"] == "high" and len(evidence) < HIGH_CONFIDENCE_EVIDENCE:
        raise RenderError(
            f"{ticker}: {name} claims high confidence on {len(evidence)} evidence "
            f"{'entry' if len(evidence) == 1 else 'entries'} -- the rubric needs at least "
            f"{HIGH_CONFIDENCE_EVIDENCE} (see 'Confidence, by rubric' in docs/verdict-schema.md)"
        )


def require_source_url(url: Any, where: str) -> None:
    """A real retrieved web address, per the schema -- not merely a present field.

    The report puts this straight into an href, so the scheme is checked as well as the
    shape: a reader clicking a citation should reach the source, and nothing an agent
    returns should become a javascript: link in a local HTML file.
    """
    if not isinstance(url, str) or not url.strip():
        raise RenderError(f"{where} has an empty source_url -- a claim with no source is not evidence")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise RenderError(
            f"{where} has source_url {url!r} -- expected a retrieved http(s) address"
        )


def validate_judge(judge: Any, ticker: str, panel: list[dict[str, Any]]) -> None:
    require_fields(judge, ("verdict", "confidence", "thesis", "rationale", "dissent", "accountant_veto_applied", "temporary_gates"), f"{ticker}: judge verdict")
    if judge["verdict"] not in VERDICTS:
        raise RenderError(f"{ticker}: judge returned verdict {judge['verdict']!r} -- expected one of {', '.join(VERDICTS)}")
    require_confidence(judge["confidence"], f"{ticker}: judge")
    if not isinstance(judge["accountant_veto_applied"], bool):
        raise RenderError(f"{ticker}: judge's accountant_veto_applied must be true or false")

    # The veto is the one place the schema fixes the judge's answer in advance: DIES at any
    # confidence forces PERMANENT with the flag set. A record that says otherwise is not an
    # unusual verdict to archive -- it is contract-invalid, and it would enter verdicts.json
    # looking exactly like a verdict the judge actually reached. The hunt drops such a stock
    # after one re-invocation rather than sending it here.
    dies = any(
        entry["persona"] == "forensic-accountant" and entry["stance"] == "DIES"
        for entry in panel
    )
    if dies and judge["verdict"] != "PERMANENT":
        raise RenderError(
            f"{ticker}: the accountant returned DIES but the judge returned "
            f"{judge['verdict']} -- the veto forces PERMANENT"
        )
    if dies and not judge["accountant_veto_applied"]:
        raise RenderError(
            f"{ticker}: the accountant returned DIES but accountant_veto_applied is false "
            "-- the veto fired and the report has to be able to say so"
        )

    # After the veto, so a DIES record is refused for the veto it broke rather than for the
    # gate that broke with it -- the same violation, but only one of the two messages tells
    # the pipeline which rule it has to satisfy.
    validate_gates(judge, ticker, {entry["persona"]: entry["stance"] for entry in panel})
    validate_judge_confidence(
        judge, ticker, {entry["persona"]: entry["confidence"] for entry in panel}
    )


def validate_gates(judge: dict[str, Any], ticker: str, stances: dict[str, str]) -> None:
    """The five gates on TEMPORARY, and the two of them the panel itself decides.

    TEMPORARY is the verdict that has to be proven -- it says the market is wrong about a
    business it has had years to price. The gates are that burden of proof made observable, so
    a reader can see which test a stock failed rather than inferring it from prose, and a
    TEMPORARY that skipped one is refused rather than archived alongside the real ones.
    """
    gates = judge["temporary_gates"]
    require_fields(gates, TEMPORARY_GATES, f"{ticker}: judge's temporary_gates")
    unknown = sorted(set(gates) - set(TEMPORARY_GATES))
    if unknown:
        raise RenderError(
            f"{ticker}: judge's temporary_gates has unknown {'gate' if len(unknown) == 1 else 'gates'} "
            f"{', '.join(unknown)} -- the gates are {', '.join(TEMPORARY_GATES)} and nothing else"
        )
    for gate in TEMPORARY_GATES:
        if not isinstance(gates[gate], bool):
            raise RenderError(f"{ticker}: judge's temporary_gates.{gate} must be true or false")

    # Two gates belong to the panel's unassigned seats, so the judge reports them rather than
    # deciding them. Asserting one the panel contradicts is the failure this catches: it would
    # let a TEMPORARY verdict clear a bar the personas that own it say was never cleared.
    derived = {
        "accountant_survives": stances["forensic-accountant"] == "SURVIVES",
        "moat_intact": stances["moat-analyst"] == "TEMPORARY",
    }
    for gate, expected in derived.items():
        if gates[gate] is not expected:
            raise RenderError(
                f"{ticker}: judge's temporary_gates.{gate} is {str(gates[gate]).lower()} but the "
                f"panel says {str(expected).lower()} -- {GATE_LABELS[gate]} is read off the panel, "
                "not decided by the judge"
            )

    if judge["verdict"] == "TEMPORARY":
        failed = [gate for gate in TEMPORARY_GATES if not gates[gate]]
        if failed:
            raise RenderError(
                f"{ticker}: judge returned TEMPORARY with "
                f"{', '.join(failed)} not met -- all five gates must hold "
                f"({'; '.join(GATE_LABELS[gate] for gate in failed)})"
            )


def validate_judge_confidence(judge: dict[str, Any], ticker: str,
                              confidences: dict[str, str]) -> None:
    """The judge's confidence caps, per 'Confidence, by rubric' in docs/verdict-schema.md.

    The judge has no evidence of its own, so its confidence is a claim about the panel's --
    and these two ceilings follow from the panel arithmetic rather than from judgement, which
    is why they are checked here instead of merely asked for in the prompt.
    """
    rank = CONFIDENCE_RANK[judge["confidence"]]

    if judge["verdict"] == "TEMPORARY":
        # Both seats have to be right for a buy case to exist, so the weaker of the two bounds
        # the verdict. Without this, a confident judge can launder two hesitant reads into a
        # high-confidence TEMPORARY, which is exactly the record a reader would act on.
        binding = min(
            ("moat-analyst", "contrarian"), key=lambda name: CONFIDENCE_RANK[confidences[name]]
        )
        if rank > CONFIDENCE_RANK[confidences[binding]]:
            raise RenderError(
                f"{ticker}: judge returned TEMPORARY at {judge['confidence']} confidence over a "
                f"{confidences[binding]}-confidence {binding} -- a TEMPORARY caps at the lower "
                "of the moat-analyst's and the contrarian's confidence"
            )

    if judge["verdict"] == "UNCLEAR" and rank > CONFIDENCE_RANK["medium"]:
        raise RenderError(
            f"{ticker}: judge returned UNCLEAR at high confidence -- an UNCLEAR says the "
            "question is open, which caps it at medium"
        )

    if judge["confidence"] == "high":
        thin = sorted(name for name, level in confidences.items() if level == "low")
        if thin:
            raise RenderError(
                f"{ticker}: judge claims high confidence over a low-confidence "
                f"{', '.join(thin)} -- the judge's confidence is bounded by the panel's"
            )


def require_fields(record: Any, fields: tuple[str, ...], where: str) -> None:
    if not isinstance(record, dict):
        raise RenderError(f"{where} must be an object")
    missing = [field for field in fields if field not in record]
    if missing:
        raise RenderError(f"{where} is missing {', '.join(missing)}")


def require_number(value: Any, where: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RenderError(f"{where} must be a number (a decimal fraction per year, e.g. -0.31)")


def require_confidence(value: Any, where: str) -> None:
    if value not in CONFIDENCES:
        raise RenderError(f"{where} returned confidence {value!r} -- expected one of {', '.join(CONFIDENCES)}")


def require_provenance(stocks: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> None:
    """Every deep-dived stock is a row the screen actually produced, unaltered.

    The screen owns these two numbers and the pipeline is told to copy them through, so a
    disagreement means a stock was hand-entered, rounded on the way past, or paired with
    the wrong run's screen output -- and the report would then print one CAGR in the
    summary and another in the near-miss table for the same ticker.
    """
    rows = {candidate["ticker"]: candidate for candidate in candidates}
    for stock in stocks:
        ticker = stock["ticker"]
        row = rows.get(ticker)
        if row is None:
            raise RenderError(
                f"{ticker} has a panel but is not in the candidates document -- "
                "the report's tables and its verdicts would describe different runs"
            )
        if stock["cagr"] != row["cagr"]:
            raise RenderError(
                f"{ticker}: cagr is {stock['cagr']} in its record but {row['cagr']} in the "
                "candidates document -- the screen owns this number"
            )
        if stock["hard_hit"] != row["hard_hit"]:
            raise RenderError(
                f"{ticker}: hard_hit is {str(stock['hard_hit']).lower()} in its record but "
                f"{str(row['hard_hit']).lower()} in the candidates document -- "
                "the screen owns this flag"
            )


# --- rendering --------------------------------------------------------------


def render(template: Template, run_date: str, screen: dict[str, Any],
           stocks: list[dict[str, Any]]) -> str:
    parameters, candidates = screen["parameters"], screen["candidates"]
    worst_first = sorted(stocks, key=lambda stock: (stock["cagr"], stock["ticker"]))
    analyzed = {stock["ticker"] for stock in worst_first}
    threshold = percent(screen["hard_hit_threshold"]) + "/yr"

    unanalyzed_hits = [
        candidate for candidate in candidates
        if candidate["hard_hit"] and candidate["ticker"] not in analyzed
    ]
    near_misses = [candidate for candidate in candidates if not candidate["hard_hit"]]

    return template.render_page(
        run_date=run_date,
        index=parameters["index"],
        years=parameters["years"],
        scan_worst=parameters["scan_worst"],
        deep_dive=parameters["deep_dive"],
        threshold=threshold,
        summary_html=render_summary(template, worst_first, threshold),
        unanalyzed_html=render_unanalyzed(template, unanalyzed_hits, parameters, threshold),
        nearmiss_html=render_near_misses(template, near_misses),
        stocks_html=render_stocks(template, worst_first, parameters),
    )


def render_summary(template: Template, stocks: list[dict[str, Any]], threshold: str) -> str:
    if not stocks:
        return template.fill("summary_empty", threshold=threshold)

    rows = [
        template.fill(
            "summary_row",
            ticker=stock["ticker"],
            cagr=percent(stock["cagr"]),
            verdict=stock["judge"]["verdict"],
            confidence=stock["judge"]["confidence"],
            thesis=stock["judge"]["thesis"],
            badge_html=veto_badge(template, stock),
        )
        for stock in stocks
    ]
    return template.fill("summary_table", rows_html="".join(rows).rstrip("\n"))


def render_unanalyzed(template: Template, candidates: list[dict[str, Any]],
                      parameters: dict[str, Any], threshold: str) -> str:
    if not candidates:
        return ""

    return template.fill(
        "unanalyzed_section",
        threshold=threshold,
        deep_dive=parameters["deep_dive"],
        rows_html=ticker_rows(template, "unanalyzed_row", candidates),
    )


def render_near_misses(template: Template, candidates: list[dict[str, Any]]) -> str:
    if not candidates:
        return template.fill("nearmiss_empty")

    return template.fill(
        "nearmiss_table", rows_html=ticker_rows(template, "nearmiss_row", candidates)
    )


def ticker_rows(template: Template, fragment: str, candidates: list[dict[str, Any]]) -> str:
    """Ticker-and-CAGR rows, worst first — the shape both candidate tables use."""
    return "".join(
        template.fill(fragment, ticker=candidate["ticker"], cagr=percent(candidate["cagr"]))
        for candidate in sorted(candidates, key=lambda c: (c["cagr"], c["ticker"]))
    ).rstrip("\n")


def render_stocks(template: Template, stocks: list[dict[str, Any]], parameters: dict[str, Any]) -> str:
    return "".join(
        template.fill(
            "stock_section",
            ticker=stock["ticker"],
            cagr=percent(stock["cagr"]),
            years=parameters["years"],
            verdict=stock["judge"]["verdict"],
            confidence=stock["judge"]["confidence"],
            thesis=stock["judge"]["thesis"],
            badge_html=veto_badge(template, stock),
            personas_html=render_panel(template, stock["panel"]),
            gates_html=render_gates(template, stock["judge"]),
            rationale_html=prose(stock["judge"]["rationale"]),
            dissent_html=(
                prose(stock["judge"]["dissent"])
                if stock["judge"]["dissent"].strip()
                else template.fill("dissent_none")
            ),
        )
        for stock in stocks
    )


def render_panel(template: Template, panel: list[dict[str, Any]]) -> str:
    ordered = sorted(panel, key=lambda entry: list(PERSONA_STANCES).index(entry["persona"]))
    return "".join(
        template.fill(
            "persona_card",
            persona=entry["persona"],
            stance=entry["stance"],
            confidence=entry["confidence"],
            thesis=entry["thesis"],
            case_html=prose(entry["case"]),
            evidence_html="".join(
                template.fill(
                    "evidence_item",
                    claim=item["claim"],
                    source_url=item["source_url"],
                    source_title=item["source_title"],
                    as_of=item["as_of"],
                )
                for item in entry["evidence"]
            ).rstrip("\n"),
        )
        for entry in ordered
    )


def render_gates(template: Template, judge: dict[str, Any]) -> str:
    """The five gates as a met/not-met list, shown whatever the verdict.

    On a TEMPORARY they are the bar the judge says it cleared; on the other two they are the
    more useful half, because they name the test the stock failed rather than leaving a reader
    to infer it from the rationale.
    """
    gates = judge["temporary_gates"]
    items = "".join(
        template.fill(
            "gate_item",
            state="met" if gates[gate] else "failed",
            mark="✓" if gates[gate] else "✗",
            label=GATE_LABELS[gate],
        )
        for gate in TEMPORARY_GATES
    ).rstrip("\n")
    return template.fill("gates_list", items_html=items)


def veto_badge(template: Template, stock: dict[str, Any]) -> str:
    return template.fill("veto_badge").strip() if stock["judge"]["accountant_veto_applied"] else ""


# --- history ----------------------------------------------------------------


def append_history(path: Path, run_date: str, parameters: dict[str, Any],
                   stocks: list[dict[str, Any]]) -> None:
    """Append this run to verdicts.json, leaving every prior run byte-identical.

    Rewriting the file is unavoidable with a JSON array, so the guarantee is about
    content: prior entries are re-emitted exactly as they were read, and the new run is
    added at the end with the same two-space pretty-printing, so a run shows up in
    `git diff` as added lines only.
    """
    history: dict[str, Any] = {"runs": []}
    if path.exists():
        existing = load_json(path, "history")
        if not isinstance(existing, dict) or not isinstance(existing.get("runs"), list):
            raise RenderError(
                f"{path} is not a templeton history file (expected an object with a 'runs' array); "
                "refusing to overwrite it"
            )
        history = existing

    history["runs"].append({
        "run_date": run_date,
        "parameters": {key: parameters[key] for key in PARAMETER_KEYS},
        "stocks": [
            {
                "ticker": stock["ticker"],
                "cagr": stock["cagr"],
                "hard_hit": stock["hard_hit"],
                "panel": stock["panel"],
                "judge": stock["judge"],
            }
            for stock in sorted(stocks, key=lambda stock: (stock["cagr"], stock["ticker"]))
        ],
    })

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# --- CLI --------------------------------------------------------------------


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a templeton hunt to a dated HTML report and append it to verdicts.json.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  uv run scripts/render_report.py --candidates run/candidates.json \\\n"
            "      --verdicts run/verdicts.json\n"
            "  uv run scripts/render_report.py --candidates run/candidates.json \\\n"
            "      --verdicts run/WOLF.json --verdicts run/ENPH.json"
        ),
    )
    parser.add_argument("--candidates", required=True, type=Path,
                        help="the screen's candidates document (parameters plus scanned tickers)")
    parser.add_argument("--verdicts", required=True, type=Path, action="append",
                        metavar="PATH",
                        help="per-stock records for the deep-dive set: one record, an array "
                             "of them, or {'stocks': [...]}. Repeat for one file per stock")
    parser.add_argument("--run-date", default=None,
                        help="the run's date as YYYY-MM-DD; defaults to today")
    parser.add_argument("--reports-dir", default=Path("reports"), type=Path,
                        help="where the dated HTML report is written (default: reports)")
    parser.add_argument("--history", default=Path("verdicts.json"), type=Path,
                        help="the append-only run history (default: verdicts.json)")
    parser.add_argument("--no-history", action="store_true",
                        help="render the report only, leaving the history untouched")
    return parser.parse_args(argv)


def resolve_run_date(given: str | None) -> str:
    if given is None:
        return dt.date.today().isoformat()
    try:
        return dt.date.fromisoformat(given).isoformat()
    except ValueError:
        raise RenderError(f"--run-date must be YYYY-MM-DD, got {given!r}") from None


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    try:
        run_date = resolve_run_date(arguments.run_date)
        screen = read_candidates(load_json(arguments.candidates, "candidates"))
        stocks = read_verdict_files(arguments.verdicts)
        require_provenance(stocks, screen["candidates"])
        template = Template.load(TEMPLATE)

        document = render(template, run_date, screen, stocks)

        report_path = arguments.reports_dir / f"{run_date}-hunt.html"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(document, encoding="utf-8")

        history_path = None if arguments.no_history else arguments.history
        if history_path is not None:
            append_history(history_path, run_date, screen["parameters"], stocks)
    except RenderError as error:
        print(f"render_report: {error}", file=sys.stderr)
        return 1

    print(json.dumps({
        "report": str(report_path),
        "history": None if history_path is None else str(history_path),
        "stocks": len(stocks),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
