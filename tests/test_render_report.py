"""CLI-level tests for the report renderer (ticket 03).

Seam 2 from SPEC.md: everything here goes through the renderer's command line and
asserts on the artifacts it writes — the HTML report and `verdicts.json`. Nothing
imports the script's internals, so the renderer can be restructured freely.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RENDERER = REPO_ROOT / "scripts" / "render_report.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

MIXED_CANDIDATES = FIXTURES / "candidates-mixed.json"
MIXED_VERDICTS = FIXTURES / "verdicts-mixed.json"
CALM_CANDIDATES = FIXTURES / "candidates-zero-hard-hits.json"
EMPTY_VERDICTS = FIXTURES / "verdicts-empty.json"


def render(tmp_path: Path, *extra: str, candidates: Path = MIXED_CANDIDATES,
           verdicts: Path = MIXED_VERDICTS, run_date: str = "2026-07-31",
           check: bool = True) -> subprocess.CompletedProcess[str]:
    """Invoke the renderer CLI, defaulting to the mixed fixtures in a temp tree."""
    command = [
        "uv", "run", "--script", str(RENDERER),
        "--candidates", str(candidates),
        "--verdicts", str(verdicts),
        "--run-date", run_date,
        "--reports-dir", str(tmp_path / "reports"),
    ]
    if not any(argument in ("--history", "--no-history") for argument in extra):
        command += ["--history", str(tmp_path / "verdicts.json")]
    command += list(extra)
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise AssertionError(f"renderer failed ({result.returncode}):\n{result.stderr}")
    return result


def report_of(result: subprocess.CompletedProcess[str]) -> str:
    return Path(json.loads(result.stdout)["report"]).read_text()


def section(html: str, section_id: str) -> str:
    """The inner HTML of <section id="...">, so assertions can be scoped to one table."""
    match = re.search(
        rf'<section[^>]*\bid="{section_id}"[^>]*>(.*?)</section>', html, re.DOTALL
    )
    assert match, f"no <section id={section_id!r}> in the report"
    return match.group(1)


# --- the report file itself -------------------------------------------------


def test_writes_dated_report_into_the_reports_directory(tmp_path):
    result = render(tmp_path)

    written = json.loads(result.stdout)["report"]
    assert written == str(tmp_path / "reports" / "2026-07-31-hunt.html")
    assert Path(written).is_file()


def test_report_is_a_complete_html_document_with_the_run_parameters(tmp_path):
    html = report_of(render(tmp_path))

    assert html.lstrip().lower().startswith("<!doctype html>")
    assert html.rstrip().endswith("</html>")
    assert "2026-07-31" in html
    for parameter in ("sp500", "5", "100", "2"):
        assert parameter in html


# --- summary table ----------------------------------------------------------


def test_summary_table_carries_verdict_confidence_and_thesis_per_stock(tmp_path):
    summary = section(report_of(render(tmp_path)), "summary")

    assert "WRK" in summary and "BAD" in summary
    assert "TEMPORARY" in summary and "PERMANENT" in summary
    assert "medium" in summary and "high" in summary
    assert "A cyclical trough in a business that still holds its share" in summary
    assert "the balance sheet does not survive to see the recovery" in summary


def test_summary_table_formats_cagr_as_a_percentage_worst_first(tmp_path):
    summary = section(report_of(render(tmp_path)), "summary")

    assert "-45.5%" in summary
    assert "-31.2%" in summary
    assert "-0.4551" not in summary
    assert summary.index("BAD") < summary.index("WRK")


def test_summary_table_badges_the_accountant_veto_only_where_it_applied(tmp_path):
    summary = section(report_of(render(tmp_path)), "summary")

    bad_row, wrk_row = summary.split("WRK")[0], summary.split("WRK")[1]
    assert "veto" in bad_row.lower()
    assert "veto" not in wrk_row.lower()


# --- near-miss table --------------------------------------------------------


def test_near_miss_table_lists_only_candidates_that_missed_the_bar(tmp_path):
    near_misses = section(report_of(render(tmp_path)), "near-misses")

    assert "NEAR" in near_misses and "-19.8%" in near_misses
    assert "MILD" in near_misses and "-4.2%" in near_misses
    for hard_hit in ("BAD", "WRK", "SKIP", "EDGE"):
        assert hard_hit not in near_misses


def test_hard_hits_beyond_the_deep_dive_cap_are_listed_not_dropped(tmp_path):
    html = report_of(render(tmp_path))
    unanalyzed = section(html, "unanalyzed")

    assert "SKIP" in unanalyzed and "EDGE" in unanalyzed
    assert "-25.0%" in unanalyzed and "-20.0%" in unanalyzed


# --- per-stock persona sections --------------------------------------------


def test_each_stock_section_shows_all_four_personas_with_stance_and_case(tmp_path):
    panel = section(report_of(render(tmp_path)), "stock-BAD")

    for persona in ("forensic-accountant", "moat-analyst", "short-seller", "contrarian"):
        assert persona in panel
    assert "DIES" in panel
    assert "Net debt of $4.1bn against trailing EBITDA of $0.3bn is 13.7x" in panel
    assert "My brief is to steelman the buy" in panel


def test_stock_section_renders_evidence_with_links_and_as_of_dates(tmp_path):
    panel = section(report_of(render(tmp_path)), "stock-BAD")

    assert 'href="https://www.sec.gov/Archives/edgar/data/0000001/bad-10q.htm"' in panel
    assert "10-Q, quarter ended 2026-03-31" in panel
    assert "2026-05-12" in panel


def test_stock_section_shows_the_judge_rationale_and_dissent(tmp_path):
    panel = section(report_of(render(tmp_path)), "stock-BAD")

    assert "forces PERMANENT regardless of how the rest of the panel landed" in panel
    assert "would be a buy at a different point in the capital structure" in panel


def test_prose_paragraph_breaks_survive_and_markup_is_escaped(tmp_path):
    html = report_of(render(tmp_path))

    assert "<p>The accountant returned DIES" in html
    assert "<p>The veto is doing real work here" in html
    assert "margins &amp; mix pressure that &lt;reverses&gt;" in html
    assert "<reverses>" not in html


# --- the calm-market run ----------------------------------------------------


def test_zero_hard_hits_still_renders_a_valid_report_with_near_misses(tmp_path):
    html = report_of(render(tmp_path, candidates=CALM_CANDIDATES, verdicts=EMPTY_VERDICTS))

    assert html.rstrip().endswith("</html>")
    near_misses = section(html, "near-misses")
    assert "CALM" in near_misses and "-19.0%" in near_misses
    assert "FLAT" in near_misses


def test_zero_hard_hits_says_so_instead_of_showing_an_empty_verdict_table(tmp_path):
    html = report_of(render(tmp_path, candidates=CALM_CANDIDATES, verdicts=EMPTY_VERDICTS))

    summary = section(html, "summary")
    assert "no stock" in summary.lower()
    assert "<tbody>" not in summary
    assert "forensic-accountant" not in html


# --- per-stock verdict files (the shape a hunt writes) ----------------------


def per_stock_files(directory: Path) -> list[Path]:
    """The mixed fixture split into one file per stock, as the hunt writes them."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for stock in json.loads(MIXED_VERDICTS.read_text())["stocks"]:
        path = directory / f"{stock['ticker']}.json"
        path.write_text(json.dumps(stock, indent=2))
        paths.append(path)
    return paths


def test_a_lone_per_stock_record_needs_no_stocks_wrapper(tmp_path):
    first, _ = per_stock_files(tmp_path / "run")

    result = render(tmp_path, verdicts=first)

    assert json.loads(result.stdout)["stocks"] == 1
    assert "WRK" in section(report_of(result), "summary")


def test_repeated_verdicts_flags_merge_into_one_run(tmp_path):
    first, second = per_stock_files(tmp_path / "run")

    result = render(tmp_path, "--verdicts", str(second), verdicts=first)

    assert json.loads(result.stdout)["stocks"] == 2
    summary = section(report_of(result), "summary")
    assert "WRK" in summary and "BAD" in summary
    history = json.loads((tmp_path / "verdicts.json").read_text())
    assert [stock["ticker"] for stock in history["runs"][0]["stocks"]] == ["BAD", "WRK"]


def test_splitting_the_verdicts_across_files_renders_the_same_report(tmp_path):
    whole, split = tmp_path / "whole", tmp_path / "split"
    first, second = per_stock_files(split / "run")

    combined = report_of(render(whole))
    merged = report_of(render(split, "--verdicts", str(first), verdicts=second))

    assert merged == combined


def test_the_same_ticker_in_two_verdicts_files_is_refused(tmp_path):
    first, _ = per_stock_files(tmp_path / "run")
    again = first.parent / "WRK-second-panel.json"
    again.write_text(first.read_text())

    result = render(tmp_path, "--verdicts", str(again), verdicts=first, check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr
    assert not (tmp_path / "reports").exists()
    assert not (tmp_path / "verdicts.json").exists()


def test_a_broken_per_stock_file_is_named_in_the_error(tmp_path):
    broken = tmp_path / "run" / "WOLF.json"
    broken.parent.mkdir()
    broken.write_text('{"ticker": "WOLF", "cagr": -0.4}')

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "WOLF.json" in result.stderr and "panel" in result.stderr


# --- verdicts.json ----------------------------------------------------------


def test_history_records_the_run_date_parameters_and_stocks(tmp_path):
    render(tmp_path)

    history = json.loads((tmp_path / "verdicts.json").read_text())
    assert list(history) == ["runs"]
    (run,) = history["runs"]
    assert run["run_date"] == "2026-07-31"
    assert run["parameters"] == {
        "index": "sp500", "years": 5, "scan_worst": 100, "deep_dive": 2
    }
    assert [stock["ticker"] for stock in run["stocks"]] == ["BAD", "WRK"]
    assert run["stocks"][0]["judge"]["accountant_veto_applied"] is True
    assert len(run["stocks"][0]["panel"]) == 4


def test_history_only_holds_deep_dived_stocks_never_near_misses(tmp_path):
    render(tmp_path)

    text = (tmp_path / "verdicts.json").read_text()
    assert "NEAR" not in text and "MILD" not in text and "SKIP" not in text


def test_a_second_run_appends_and_leaves_the_first_run_byte_identical(tmp_path):
    render(tmp_path)
    first_write = (tmp_path / "verdicts.json").read_text()

    render(tmp_path, run_date="2026-08-07")
    second_write = (tmp_path / "verdicts.json").read_text()

    history = json.loads(second_write)
    assert [run["run_date"] for run in history["runs"]] == ["2026-07-31", "2026-08-07"]

    assert runs_block(first_write) in second_write


def runs_block(history_text: str) -> str:
    """The text of the runs array's entries, exactly as written to disk."""
    return history_text.split('"runs": [\n', 1)[1].split("\n  ]", 1)[0]


def test_history_is_pretty_printed_so_a_new_run_diffs_as_added_lines(tmp_path):
    render(tmp_path)
    text = (tmp_path / "verdicts.json").read_text()

    assert text.startswith('{\n  "runs": [\n')
    assert text.endswith("\n")


def test_no_history_flag_renders_the_report_without_touching_the_history(tmp_path):
    result = render(tmp_path, "--no-history")

    assert json.loads(result.stdout)["history"] is None
    assert not (tmp_path / "verdicts.json").exists()
    assert Path(json.loads(result.stdout)["report"]).is_file()


def test_unreadable_history_fails_loudly_and_leaves_the_file_untouched(tmp_path):
    history = tmp_path / "verdicts.json"
    history.write_text("{ this is not json")

    result = render(tmp_path, check=False)

    assert result.returncode != 0
    assert "verdicts.json" in result.stderr
    assert history.read_text() == "{ this is not json"


def test_history_without_a_runs_array_is_refused_rather_than_overwritten(tmp_path):
    history = tmp_path / "verdicts.json"
    history.write_text('{"something_else": []}')

    result = render(tmp_path, check=False)

    assert result.returncode != 0
    assert "runs" in result.stderr
    assert history.read_text() == '{"something_else": []}'


# --- loud failure on bad input ---------------------------------------------


def test_verdict_outside_the_fixed_enum_is_rejected_with_the_ticker_named(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][1]["judge"]["verdict"] = "PROBABLY_FINE"
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "BAD" in result.stderr and "PROBABLY_FINE" in result.stderr
    assert not (tmp_path / "reports").exists()


def test_a_panel_missing_a_persona_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["panel"] = verdicts["stocks"][0]["panel"][:3]
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "contrarian" in result.stderr


def test_a_stock_record_without_hard_hit_is_rejected_not_assumed(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    del verdicts["stocks"][1]["hard_hit"]
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "hard_hit" in result.stderr
    assert not (tmp_path / "verdicts.json").exists()


def test_the_screens_own_hard_hit_threshold_labels_the_tables(tmp_path):
    candidates = json.loads(MIXED_CANDIDATES.read_text())
    candidates["hard_hit_threshold"] = -0.25
    restated = tmp_path / "candidates-with-threshold.json"
    restated.write_text(json.dumps(candidates))

    html = report_of(render(tmp_path, candidates=restated))

    assert "-25.0%/yr" in section(html, "near-misses")
    assert "-20.0%/yr" not in html


def test_evidence_without_a_source_url_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    del verdicts["stocks"][0]["panel"][1]["evidence"][0]["source_url"]
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "source_url" in result.stderr


def test_a_duplicated_panel_seat_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    panel = verdicts["stocks"][0]["panel"]
    panel.append(json.loads(json.dumps(panel[3])))
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "contrarian" in result.stderr
    assert not (tmp_path / "reports").exists()


def test_a_fifth_persona_in_the_panel_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    panel = verdicts["stocks"][0]["panel"]
    intruder = json.loads(json.dumps(panel[3]))
    intruder["persona"] = "macro-strategist"
    panel.append(intruder)
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "macro-strategist" in result.stderr


@pytest.mark.parametrize("url", ["", "   ", "javascript:alert(1)", "sec.gov/filing", "ftp://sec.gov/f"])
def test_evidence_needs_a_retrieved_http_url_not_just_the_field(tmp_path, url):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["panel"][1]["evidence"][0]["source_url"] = url
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "source_url" in result.stderr
    assert not (tmp_path / "reports").exists()


# --- provenance: the screen owns cagr and hard_hit --------------------------


def test_a_stock_absent_from_the_candidates_document_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["ticker"] = "GHOST"
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "GHOST" in result.stderr


def test_a_cagr_that_disagrees_with_the_screen_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["cagr"] = -0.31  # rounded on the way past
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "-0.3124" in result.stderr


def test_a_hard_hit_flag_that_disagrees_with_the_screen_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["hard_hit"] = False
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "hard_hit" in result.stderr


# --- the accountant veto is not optional ------------------------------------


def test_a_dies_accountant_with_a_non_permanent_verdict_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][1]["judge"]["verdict"] = "TEMPORARY"  # BAD's accountant returned DIES
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "BAD" in result.stderr and "DIES" in result.stderr
    assert not (tmp_path / "verdicts.json").exists()


def test_a_dies_accountant_with_the_veto_flag_unset_is_rejected(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][1]["judge"]["accountant_veto_applied"] = False
    broken = tmp_path / "broken-verdicts.json"
    broken.write_text(json.dumps(verdicts))

    result = render(tmp_path, verdicts=broken, check=False)

    assert result.returncode != 0
    assert "accountant_veto_applied" in result.stderr


def test_a_surviving_accountant_leaves_the_judge_free(tmp_path):
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    verdicts["stocks"][0]["judge"]["verdict"] = "UNCLEAR"  # WRK's accountant returned SURVIVES
    allowed = tmp_path / "allowed-verdicts.json"
    allowed.write_text(json.dumps(verdicts))

    summary = section(report_of(render(tmp_path, verdicts=allowed)), "summary")

    assert "UNCLEAR" in summary


# --- the standard of proof on TEMPORARY -------------------------------------
#
# TEMPORARY is the verdict a reader acts on, so the renderer treats a claim to it the way it
# treats the veto: a record that does not support its own verdict is refused rather than
# archived next to the ones that earned it. WRK is the fixture's earned TEMPORARY (all four
# gates met); BAD's veto fired, so its first gate fails.


def broken(tmp_path: Path, mutate) -> Path:
    """The mixed fixture with one deliberate contract violation, written to a temp file."""
    verdicts = json.loads(MIXED_VERDICTS.read_text())
    mutate(verdicts["stocks"][0], verdicts["stocks"][1])  # WRK, BAD
    path = tmp_path / "broken-verdicts.json"
    path.write_text(json.dumps(verdicts))
    return path


def test_the_gates_are_shown_for_every_verdict_not_just_temporary(tmp_path):
    html = report_of(render(tmp_path))

    earned = section(html, "stock-WRK")
    assert "gate-met" in earned and "gate-failed" not in earned

    vetoed = section(html, "stock-BAD")
    assert "the accountant returned SURVIVES" in vetoed
    assert "gate-failed" in vetoed


def test_a_temporary_verdict_with_a_failed_gate_is_rejected(tmp_path):
    def no_catalyst(wrk, bad):
        wrk["judge"]["temporary_gates"]["catalyst_named"] = False

    result = render(tmp_path, verdicts=broken(tmp_path, no_catalyst), check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "catalyst_named" in result.stderr
    assert not (tmp_path / "verdicts.json").exists()


def test_a_sound_business_at_a_full_price_cannot_be_temporary(tmp_path):
    """The four business gates can all hold on a stock with nothing left for a buyer.

    This is the failure the price gate exists for: solvent, intact, catalyst dated, bear case
    answered -- and the recovery already paid for. TEMPORARY is the verdict a reader acts on,
    so it is the one that has to survive the price test.
    """
    def fully_valued(wrk, bad):
        wrk["judge"]["temporary_gates"]["margin_of_safety"] = False

    result = render(tmp_path, verdicts=broken(tmp_path, fully_valued), check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "margin_of_safety" in result.stderr
    assert "discount to normalised value" in result.stderr


def test_a_moat_analyst_on_permanent_blocks_a_temporary_verdict(tmp_path):
    def broken_moat(wrk, bad):
        moat = next(entry for entry in wrk["panel"] if entry["persona"] == "moat-analyst")
        moat["stance"] = "PERMANENT"
        wrk["judge"]["temporary_gates"]["moat_intact"] = False

    result = render(tmp_path, verdicts=broken(tmp_path, broken_moat), check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "moat_intact" in result.stderr


def test_a_gate_the_panel_contradicts_is_rejected(tmp_path):
    """The judge reports the two derived gates; it does not get to decide them."""
    def overruled(wrk, bad):
        moat = next(entry for entry in wrk["panel"] if entry["persona"] == "moat-analyst")
        moat["stance"] = "PERMANENT"  # gates still claim moat_intact

    result = render(tmp_path, verdicts=broken(tmp_path, overruled), check=False)

    assert result.returncode != 0
    assert "moat_intact" in result.stderr and "the panel says" in result.stderr


def test_a_judge_verdict_without_the_gates_is_rejected(tmp_path):
    def no_gates(wrk, bad):
        del wrk["judge"]["temporary_gates"]

    result = render(tmp_path, verdicts=broken(tmp_path, no_gates), check=False)

    assert result.returncode != 0
    assert "temporary_gates" in result.stderr


@pytest.mark.parametrize("mutation, expected", [
    (lambda gates: gates.pop("bear_case_answered"), "bear_case_answered"),
    (lambda gates: gates.update(vibes_check=True), "vibes_check"),
    (lambda gates: gates.update(catalyst_named="yes"), "catalyst_named"),
])
def test_a_malformed_gate_set_is_rejected(tmp_path, mutation, expected):
    def mutate(wrk, bad):
        mutation(wrk["judge"]["temporary_gates"])

    result = render(tmp_path, verdicts=broken(tmp_path, mutate), check=False)

    assert result.returncode != 0
    assert expected in result.stderr


def test_all_four_gates_met_still_leaves_the_judge_free_to_decline(tmp_path):
    """The gates are necessary, not sufficient -- a cleared bar is not a verdict."""
    def declines(wrk, bad):
        wrk["judge"]["verdict"] = "UNCLEAR"

    path = broken(tmp_path, declines)  # not broken at all, in this one case
    summary = section(report_of(render(tmp_path, verdicts=path)), "summary")

    assert "UNCLEAR" in summary


# --- confidence is a claim about the record ----------------------------------


def test_a_temporary_above_its_confidence_cap_is_rejected(tmp_path):
    """A TEMPORARY caps at the lower of the moat analyst's and the contrarian's."""
    def overconfident(wrk, bad):
        wrk["judge"]["confidence"] = "high"  # over two medium-confidence seats

    result = render(tmp_path, verdicts=broken(tmp_path, overconfident), check=False)

    assert result.returncode != 0
    assert "WRK" in result.stderr and "caps at the lower" in result.stderr


def test_an_unclear_at_high_confidence_is_rejected(tmp_path):
    def certain_it_is_uncertain(wrk, bad):
        wrk["judge"]["verdict"] = "UNCLEAR"
        wrk["judge"]["confidence"] = "high"

    result = render(tmp_path, verdicts=broken(tmp_path, certain_it_is_uncertain), check=False)

    assert result.returncode != 0
    assert "UNCLEAR" in result.stderr and "caps it at medium" in result.stderr


def test_a_judge_at_high_confidence_over_a_low_confidence_seat_is_rejected(tmp_path):
    def thin_panel(wrk, bad):
        moat = next(entry for entry in bad["panel"] if entry["persona"] == "moat-analyst")
        moat["confidence"] = "low"  # BAD's judge returned high

    result = render(tmp_path, verdicts=broken(tmp_path, thin_panel), check=False)

    assert result.returncode != 0
    assert "BAD" in result.stderr and "moat-analyst" in result.stderr


def test_a_persona_claiming_high_confidence_on_thin_evidence_is_rejected(tmp_path):
    def inflated(wrk, bad):
        short = next(entry for entry in wrk["panel"] if entry["persona"] == "short-seller")
        short["confidence"] = "high"  # on its single citation

    result = render(tmp_path, verdicts=broken(tmp_path, inflated), check=False)

    assert result.returncode != 0
    assert "short-seller" in result.stderr and "high confidence" in result.stderr


def test_candidates_document_without_candidates_is_rejected(tmp_path):
    candidates = tmp_path / "broken-candidates.json"
    candidates.write_text('{"parameters": {"index": "sp500"}}')

    result = render(tmp_path, candidates=candidates, check=False)

    assert result.returncode != 0
    assert "candidates" in result.stderr


@pytest.mark.parametrize("missing", ["--candidates", "--verdicts"])
def test_a_missing_input_file_reports_the_path(tmp_path, missing):
    overrides = {"candidates": MIXED_CANDIDATES, "verdicts": MIXED_VERDICTS}
    overrides[missing.lstrip("-")] = tmp_path / "nope.json"

    result = render(tmp_path, check=False, **overrides)

    assert result.returncode != 0
    assert "nope.json" in result.stderr
