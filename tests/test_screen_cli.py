"""CLI-level tests for the deterministic screen (Seam 1 in SPEC.md).

Every test drives `scripts/screen.py` as a subprocess against an injected offline
price fixture and asserts on the emitted candidates JSON. Nothing here imports the
script, so its internals stay free to change.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCREEN = REPO_ROOT / "scripts" / "screen.py"


def run_screen(*args):
    return subprocess.run(
        ["uv", "run", "--script", str(SCREEN), *(str(a) for a in args)],
        capture_output=True,
        text=True,
    )


def series(*pairs):
    """A price history from (date, close) pairs, in the fixture's wire format."""
    return [{"date": date, "close": close} for date, close in pairs]


def write_fixture(tmp_path, prices):
    path = tmp_path / "prices.json"
    path.write_text(json.dumps(prices) if not isinstance(prices, str) else prices)
    return path


def screen_fixture(tmp_path, prices, *args):
    """Run the screen against a fixture, asserting it succeeded, and return the doc."""
    result = run_screen("--price-fixture", write_fixture(tmp_path, prices), *args)
    assert result.returncode == 0, f"stderr:\n{result.stderr}"
    return json.loads(result.stdout)


def test_cagr_math_and_the_inclusive_hard_hit_boundary(tmp_path):
    # 2021-01-01 -> 2025-01-01 is 1461 days, which is exactly 4.0 years at 365.25
    # days/year. 0.8 ** 4 == 0.4096, so 100.00 -> 40.96 is exactly -20.0%/yr: the
    # hard-hit threshold, which is inclusive.
    doc = screen_fixture(
        tmp_path,
        {
            "EDGE": series(("2021-01-01", 100.0), ("2025-01-01", 40.96)),
            "OVER": series(("2021-01-01", 100.0), ("2025-01-01", 41.0)),
            "UNDER": series(("2021-01-01", 100.0), ("2025-01-01", 40.9)),
        },
        "--years",
        4,
    )

    by_ticker = {c["ticker"]: c for c in doc["candidates"]}
    assert by_ticker["EDGE"]["cagr"] == -0.2
    assert by_ticker["EDGE"]["hard_hit"] is True
    # A hair above the line is a near-miss; a hair below is a hard hit.
    assert by_ticker["OVER"]["cagr"] == pytest.approx(-0.199805, abs=1e-6)
    assert by_ticker["OVER"]["hard_hit"] is False
    assert by_ticker["UNDER"]["hard_hit"] is True


def test_cagr_is_annualised_from_the_actual_span_not_the_lookback_flag(tmp_path):
    # 2023-01-01 -> 2025-01-01 is 731 days = 2.0014y, a hair over the 2 years asked
    # for. Halving over that span is ~-29.3%/yr, not the -50% a single-period
    # calculation would report, and the divisor is the real 2.0014 not a flat 2.
    doc = screen_fixture(
        tmp_path,
        {"HALF": series(("2023-01-01", 80.0), ("2025-01-01", 40.0))},
        "--years",
        2,
    )

    (candidate,) = doc["candidates"]
    assert candidate["cagr"] == pytest.approx(-0.292726, abs=1e-6)
    assert candidate["years_of_data"] == 2.0014
    assert candidate["start_price"] == 80.0
    assert candidate["end_price"] == 40.0
    assert candidate["start_date"] == "2023-01-01"
    assert candidate["end_date"] == "2025-01-01"


def four_years_to(final_close):
    """A four-year history, 100.0 -> final_close. Exactly 1461 days, so the span is 4.0y."""
    return series(("2021-01-01", 100.0), ("2025-01-01", final_close))


def five_years_to(final_close):
    """A five-year history, for tests that invoke the default 5-year lookback."""
    return series(("2020-01-01", 100.0), ("2025-01-01", final_close))


def test_candidates_are_ranked_worst_cagr_first(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {
            "MILD": four_years_to(90.0),
            "WORST": four_years_to(1.0),
            "RISER": four_years_to(250.0),
            "BAD": four_years_to(20.0),
        },
        "--years",
        4,
    )

    assert [c["ticker"] for c in doc["candidates"]] == ["WORST", "BAD", "MILD", "RISER"]
    assert [c["rank"] for c in doc["candidates"]] == [1, 2, 3, 4]


def test_ties_are_broken_alphabetically_so_ordering_is_stable(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {"ZZZ": four_years_to(40.96), "AAA": four_years_to(40.96), "MMM": four_years_to(40.96)},
        "--years",
        4,
    )

    assert [c["ticker"] for c in doc["candidates"]] == ["AAA", "MMM", "ZZZ"]


def test_scan_set_is_truncated_to_the_worst_n(tmp_path):
    prices = {f"T{i:03d}": four_years_to(float(i + 1)) for i in range(30)}

    doc = screen_fixture(tmp_path, prices, "--years", 4, "--scan-worst", 5)

    assert [c["ticker"] for c in doc["candidates"]] == ["T000", "T001", "T002", "T003", "T004"]
    assert doc["summary"]["universe_size"] == 30
    assert doc["summary"]["scanned"] == 5


def test_scan_set_reports_hard_hits_and_near_misses_together(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {
            "WRECK": four_years_to(10.0),  # ~-45%/yr
            "HARD": four_years_to(40.0),  # ~-20.1%/yr
            "NEAR": four_years_to(60.0),  # ~-12%/yr
            "FLAT": four_years_to(99.0),  # ~-0.25%/yr
        },
        "--years",
        4,
    )

    verdicts = {c["ticker"]: c["hard_hit"] for c in doc["candidates"]}
    assert verdicts == {"WRECK": True, "HARD": True, "NEAR": False, "FLAT": False}
    assert doc["summary"]["hard_hit_count"] == 2
    assert doc["summary"]["near_miss_count"] == 2
    assert doc["hard_hit_threshold"] == -0.20


def test_a_calm_market_yields_zero_hard_hits_and_still_succeeds(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {"OK": four_years_to(95.0), "GOOD": four_years_to(150.0), "FINE": four_years_to(101.0)},
        "--years",
        4,
    )

    assert doc["summary"]["hard_hit_count"] == 0
    assert doc["summary"]["near_miss_count"] == 3
    assert all(c["hard_hit"] is False for c in doc["candidates"])
    # The worst performer still leads the table -- an empty report would be useless.
    assert doc["candidates"][0]["ticker"] == "OK"


def test_run_parameters_are_echoed_for_the_report_header_and_verdict_history(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {"AAA": four_years_to(40.0)},
        "--index",
        "nasdaq100",
        "--years",
        3,
        "--scan-worst",
        25,
        "--deep-dive",
        5,
    )

    assert doc["parameters"] == {
        "index": "nasdaq100",
        "years": 3,
        "scan_worst": 25,
        "deep_dive": 5,
    }


def test_defaults_need_no_flags(tmp_path):
    doc = screen_fixture(tmp_path, {"AAA": five_years_to(40.0)})

    assert doc["parameters"] == {
        "index": "sp500",
        "years": 5,
        "scan_worst": 100,
        "deep_dive": 10,
    }


def test_output_flag_writes_the_document_to_a_file(tmp_path):
    fixture = write_fixture(tmp_path, {"AAA": five_years_to(40.0)})
    destination = tmp_path / "candidates.json"

    result = run_screen("--price-fixture", fixture, "--output", destination)

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert json.loads(destination.read_text())["candidates"][0]["ticker"] == "AAA"


def test_deep_dive_set_is_the_worst_k_hard_hits(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {
            "WORST": four_years_to(1.0),
            "SECOND": four_years_to(5.0),
            "THIRD": four_years_to(20.0),
            "NEAR": four_years_to(60.0),
        },
        "--years",
        4,
        "--deep-dive",
        2,
    )

    assert doc["deep_dive_set"] == ["WORST", "SECOND"]
    assert doc["summary"]["deep_dive_count"] == 2


def test_deep_dive_set_never_pads_with_near_misses(tmp_path):
    # SPEC.md glossary is explicit: near-misses are reported but not sent to the panel,
    # even when that leaves the panel with less work than K.
    doc = screen_fixture(
        tmp_path,
        {"ONE": four_years_to(20.0), "NEAR": four_years_to(60.0), "MILD": four_years_to(90.0)},
        "--years",
        4,
        "--deep-dive",
        10,
    )

    assert doc["deep_dive_set"] == ["ONE"]
    assert len(doc["candidates"]) == 3


def test_zero_hard_hits_means_an_empty_deep_dive_set(tmp_path):
    doc = screen_fixture(
        tmp_path,
        {"OK": four_years_to(95.0), "GOOD": four_years_to(150.0)},
        "--years",
        4,
    )

    assert doc["deep_dive_set"] == []
    assert doc["summary"]["deep_dive_count"] == 0


def test_the_deep_dive_set_is_drawn_from_the_scan_set_not_the_whole_universe(tmp_path):
    # A hard hit that the scan-set truncation cut must not reappear in the deep-dive set.
    doc = screen_fixture(
        tmp_path,
        {f"T{i:02d}": four_years_to(float(i + 1)) for i in range(10)},
        "--years",
        4,
        "--scan-worst",
        3,
        "--deep-dive",
        10,
    )

    assert doc["deep_dive_set"] == ["T00", "T01", "T02"]


def assert_failed_loudly(result, *expected_fragments):
    assert result.returncode != 0, f"expected a non-zero exit, got stdout:\n{result.stdout}"
    assert result.stdout == "", "a failed run must emit no candidates document"
    for fragment in expected_fragments:
        assert fragment in result.stderr, f"{fragment!r} not in stderr:\n{result.stderr}"


def test_an_empty_universe_fails_loudly(tmp_path):
    result = run_screen("--price-fixture", write_fixture(tmp_path, {}))

    assert_failed_loudly(result, "no tickers to screen")


def test_unparseable_price_data_fails_loudly(tmp_path):
    result = run_screen("--price-fixture", write_fixture(tmp_path, "{not json at all"))

    assert_failed_loudly(result, "not valid JSON")


def test_a_missing_price_fixture_fails_loudly(tmp_path):
    result = run_screen("--price-fixture", tmp_path / "absent.json")

    assert_failed_loudly(result, "price fixture not found")


def test_price_data_of_the_wrong_shape_fails_loudly(tmp_path):
    result = run_screen("--price-fixture", write_fixture(tmp_path, {"AAA": {"close": 3}}))

    assert_failed_loudly(result, "AAA must map to a list")


def test_garbage_closes_across_the_whole_universe_fail_loudly(tmp_path):
    result = run_screen(
        "--price-fixture",
        write_fixture(
            tmp_path,
            {
                "EMPTY": [],
                "NULLS": series(("2021-01-01", None), ("2025-01-01", None)),
                "ZEROS": series(("2021-01-01", 0), ("2025-01-01", 0)),
                "TEXT": series(("2021-01-01", "n/a"), ("2025-01-01", "n/a")),
            },
        ),
    )

    assert_failed_loudly(result, "no usable price history for any of the 4 tickers")


def test_a_single_priced_ticker_survives_a_garbage_universe(tmp_path):
    # Partial breakage must not sink the run: bad tickers are excluded with a reason.
    doc = screen_fixture(
        tmp_path,
        {
            "GOOD": series(("2021-01-01", 100.0), ("2025-01-01", 40.0)),
            "NULLS": series(("2021-01-01", None), ("2025-01-01", None)),
            "TOOSHORT": series(("2024-12-01", 100.0), ("2025-01-01", 40.0)),
        },
        "--years",
        4,
    )

    assert [c["ticker"] for c in doc["candidates"]] == ["GOOD"]
    assert {e["ticker"] for e in doc["excluded"]} == {"NULLS", "TOOSHORT"}
    assert doc["summary"] == {
        "universe_size": 3,
        "priced": 1,
        "excluded_count": 2,
        "scanned": 1,
        "hard_hit_count": 1,
        "near_miss_count": 0,
        "deep_dive_count": 1,
    }


def test_a_history_too_short_for_the_lookback_is_excluded(tmp_path):
    result = run_screen(
        "--price-fixture",
        write_fixture(tmp_path, {"IPO": series(("2024-12-01", 100.0), ("2025-01-01", 10.0))}),
    )

    # -90% in a month annualises to nonsense; refusing to guess beats a fake -100%/yr.
    assert_failed_loudly(result, "no usable price history", "0.08y of the 5y lookback")


def test_a_short_history_cannot_outrank_a_genuine_multi_year_wreck(tmp_path):
    # The whole point of the coverage rule. NEWLISTING fell 15% in six months, which
    # annualises to about -28%/yr -- worse-looking than WRECK's real four-year -21%/yr.
    # Ranking them together would put a stock the market never punished for years at
    # the top of the deep-dive set (SPEC.md: the scan set is one lookback window).
    doc = screen_fixture(
        tmp_path,
        {
            "WRECK": four_years_to(39.0),
            "NEWLISTING": series(("2024-07-01", 100.0), ("2025-01-01", 85.0)),
        },
        "--years",
        4,
    )

    assert [c["ticker"] for c in doc["candidates"]] == ["WRECK"]
    assert doc["deep_dive_set"] == ["WRECK"]
    assert doc["excluded"] == [{"ticker": "NEWLISTING", "reason": "only 0.50y of the 4y lookback"}]


def test_a_ticker_the_price_source_returned_nothing_for_is_named_not_dropped(tmp_path):
    # Silence from the price source must be visible in the document, not just absent:
    # a universe that quietly shrinks to whatever Yahoo felt like sending is the
    # silently-wrong-numbers failure this tool exists to avoid.
    doc = screen_fixture(
        tmp_path,
        {"GOOD": four_years_to(40.0), "SILENT": []},
        "--years",
        4,
    )

    assert doc["summary"]["universe_size"] == 2
    assert doc["summary"]["priced"] == 1
    assert doc["excluded"] == [
        {"ticker": "SILENT", "reason": "no usable closes from the price source"}
    ]


def test_nonsense_flag_values_fail_loudly(tmp_path):
    fixture = write_fixture(tmp_path, {"AAA": five_years_to(40.0)})

    assert_failed_loudly(run_screen("--price-fixture", fixture, "--years", 0), "--years")
    assert_failed_loudly(run_screen("--price-fixture", fixture, "--scan-worst", 0), "--scan-worst")
    assert_failed_loudly(run_screen("--price-fixture", fixture, "--deep-dive", -1), "--deep-dive")


def test_an_unknown_index_fails_loudly_and_lists_the_known_ones(tmp_path):
    result = run_screen("--index", "kospi")

    assert_failed_loudly(result, "unknown index 'kospi'", "sp500")


@pytest.mark.parametrize(
    ("given", "canonical"),
    [("nasdaq", "nasdaq100"), ("NASDAQ-100", "nasdaq100"), ("SPX", "sp500"), ("djia", "dow")],
)
def test_index_aliases_normalise_to_one_canonical_key(tmp_path, given, canonical):
    # The skill translates loose natural language; verdicts.json must still see one
    # spelling per index so runs stay diffable.
    doc = screen_fixture(tmp_path, {"AAA": five_years_to(40.0)}, "--index", given)

    assert doc["parameters"]["index"] == canonical
    assert doc["index_label"]


def test_the_document_records_where_the_prices_came_from(tmp_path):
    doc = screen_fixture(tmp_path, {"AAA": five_years_to(40.0)})

    assert doc["price_source"] == "fixture:prices.json"


def test_cumulative_return_is_computed_so_no_reader_has_to_derive_it(tmp_path):
    # -20%/yr for four years is -59.04% cumulative. Both numbers are decimal fractions.
    doc = screen_fixture(tmp_path, {"EDGE": four_years_to(40.96)}, "--years", 4)

    (candidate,) = doc["candidates"]
    assert candidate["cagr"] == -0.2
    assert candidate["total_return"] == pytest.approx(-0.5904, abs=1e-6)


def test_intermediate_prices_do_not_affect_cagr(tmp_path):
    # Only the first and last valid closes matter; the path between them does not.
    doc = screen_fixture(
        tmp_path,
        {
            "SPIKY": series(
                ("2021-01-01", 100.0),
                ("2022-06-01", 400.0),
                ("2023-06-01", 5.0),
                ("2025-01-01", 40.96),
            )
        },
        "--years",
        4,
    )

    (candidate,) = doc["candidates"]
    assert candidate["cagr"] == -0.2


# --- Live checks -------------------------------------------------------------
#
# Opt-in only: the default suite must stay deterministic and offline (SPEC.md,
# "Testing Decisions"). These exist because the failure they catch is invisible to
# fixtures -- Wikipedia moving a constituent table, or Yahoo rate-limiting -- and the
# alternative is noticing by hand. Run them with:
#
#     TEMPLETON_LIVE_TESTS=1 uv run --with pytest pytest tests/test_screen_cli.py
#
# A failure here means the world changed, not that the logic broke.

live_only = pytest.mark.skipif(
    os.environ.get("TEMPLETON_LIVE_TESTS") != "1",
    reason="live network check; set TEMPLETON_LIVE_TESTS=1 to run",
)


@live_only
@pytest.mark.parametrize(
    ("index", "min_universe"),
    [("sp500", 450), ("nasdaq100", 90), ("dow", 28)],
)
def test_every_registered_index_still_screens_live(index, min_universe):
    result = run_screen("--index", index, "--years", 3, "--scan-worst", 5)

    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["summary"]["universe_size"] >= min_universe
    assert doc["summary"]["priced"] >= min_universe - 20
    assert len(doc["candidates"]) == 5
    assert doc["candidates"] == sorted(doc["candidates"], key=lambda c: c["cagr"])
    assert doc["price_source"] == "yfinance"
