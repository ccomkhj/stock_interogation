#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "yfinance>=0.2.40",
#   "pandas>=2.0",
#   "lxml>=5.0",
#   "requests>=2.31",
# ]
# ///
"""The deterministic half of templeton: rank an index by lookback CAGR.

Fetches the constituents of an index, batch-downloads their price history, computes
each ticker's compound annual growth rate over the available window, ranks ascending
(worst first) and emits the scan set -- the worst N -- as a JSON candidates document
with hard hits (CAGR <= -20%/yr) flagged.

Run it through uv, which resolves the inline dependencies above:

    uv run --script scripts/screen.py
    uv run --script scripts/screen.py --index nasdaq100 --years 3 --scan-worst 50

Offline, against an injected price fixture (this is the test seam -- no network, no
yfinance import):

    uv run --script scripts/screen.py --price-fixture tests/fixtures/prices.json

Failure is loud by design. Anything that would make the numbers silently wrong -- an
implausible constituent count, unparseable fixture, no usable price history -- exits
non-zero with a message on stderr rather than emitting a plausible-looking document.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

HARD_HIT_CAGR = -0.20
"""A hard hit is a lookback CAGR at or below this. Inclusive: -20%/yr qualifies."""

CAGR_PRECISION = 6
"""CAGRs are rounded to this many decimals *before* the threshold comparison, so the
boundary is exact and reproducible instead of hostage to float representation."""

PriceHistories = dict[str, list[tuple[dt.date, float]]]
"""Per-ticker close history: {"AAPL": [(date, close), ...]}. What both price sources
produce and the only shape the ranking logic knows about."""

DAYS_PER_YEAR = 365.25

MIN_WINDOW_COVERAGE = 0.9
"""A ticker must cover at least this fraction of the requested lookback to be ranked.

The scan set is "the N worst performers (by lookback CAGR)" (SPEC.md) -- one window,
compared like with like. Annualising a short history would break that: six months of
-15% compounds to about -28%/yr on paper and would outrank genuine multi-year wrecks,
putting a stock the market never punished for years at the top of the deep-dive set.
Tickers that cannot fill the window are excluded with a stated reason instead."""


USER_AGENT = "templeton-screen/0.1 (+https://github.com/ccomkhj; contrarian stock screen)"


class ScreenError(Exception):
    """A condition that must stop the run rather than produce suspect numbers."""


class InsufficientHistory(ScreenError):
    """One ticker cannot be priced. Excluded from the ranking; fatal only if all are."""

    def __init__(self, ticker: str, reason: str):
        super().__init__(f"{ticker}: {reason}")
        self.ticker = ticker
        self.reason = reason


@dataclass(frozen=True)
class Index:
    """An index universe and where to read its constituents from."""

    key: str
    label: str
    url: str
    symbol_columns: tuple[str, ...]
    min_constituents: int
    """A constituent count below this means the source page changed shape -- fail loudly
    rather than screen a truncated universe and call it the S&P 500."""


INDEXES = {
    index.key: index
    for index in (
        Index(
            key="sp500",
            label="S&P 500",
            url="https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            symbol_columns=("Symbol",),
            min_constituents=450,
        ),
        Index(
            key="nasdaq100",
            label="Nasdaq-100",
            url="https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies",
            symbol_columns=("Ticker", "Symbol"),
            min_constituents=90,
        ),
        Index(
            key="dow",
            label="Dow Jones Industrial Average",
            url="https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average",
            symbol_columns=("Symbol",),
            min_constituents=28,
        ),
    )
}

INDEX_ALIASES = {
    "s&p500": "sp500",
    "s&p 500": "sp500",
    "sp-500": "sp500",
    "spx": "sp500",
    "nasdaq": "nasdaq100",
    "nasdaq-100": "nasdaq100",
    "ndx": "nasdaq100",
    "djia": "dow",
    "dow30": "dow",
    "dow jones": "dow",
}


def resolve_index(name: str) -> Index:
    key = INDEX_ALIASES.get(name.strip().lower(), name.strip().lower())
    if key not in INDEXES:
        known = ", ".join(sorted(INDEXES))
        raise ScreenError(f"unknown index {name!r} -- known indexes: {known}")
    return INDEXES[key]


@dataclass(frozen=True)
class Candidate:
    ticker: str
    cagr: float
    hard_hit: bool
    start_date: dt.date
    end_date: dt.date
    start_price: float
    end_price: float
    years_of_data: float

    def as_dict(self, rank: int) -> dict:
        return {
            "rank": rank,
            "ticker": self.ticker,
            "cagr": self.cagr,
            "hard_hit": self.hard_hit,
            "total_return": round(self.end_price / self.start_price - 1, CAGR_PRECISION),
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "start_price": round(self.start_price, 4),
            "end_price": round(self.end_price, 4),
            "years_of_data": round(self.years_of_data, 4),
        }


def compute_candidate(
    ticker: str, history: list[tuple[dt.date, float]], lookback_years: int
) -> Candidate:
    """CAGR from the first and last usable closes, or InsufficientHistory if the ticker
    cannot fill enough of the requested lookback window to be compared fairly."""
    usable = sorted(
        (date, close)
        for date, close in history
        if close is not None and math.isfinite(close) and close > 0
    )
    if len(usable) < 2:
        raise InsufficientHistory(ticker, "no usable closes from the price source")

    (start_date, start_price), (end_date, end_price) = usable[0], usable[-1]
    years = (end_date - start_date).days / DAYS_PER_YEAR
    if years < lookback_years * MIN_WINDOW_COVERAGE:
        raise InsufficientHistory(ticker, f"only {years:.2f}y of the {lookback_years}y lookback")

    cagr = round((end_price / start_price) ** (1 / years) - 1, CAGR_PRECISION)
    return Candidate(
        ticker=ticker,
        cagr=cagr,
        hard_hit=cagr <= HARD_HIT_CAGR,
        start_date=start_date,
        end_date=end_date,
        start_price=start_price,
        end_price=end_price,
        years_of_data=years,
    )


def load_fixture(path: Path) -> PriceHistories:
    """Read an offline price fixture: {"TICKER": [{"date": "...", "close": ...}, ...]}."""
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        raise ScreenError(f"price fixture not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise ScreenError(f"price fixture {path} is not valid JSON: {exc}") from None

    if not isinstance(raw, dict):
        raise ScreenError(
            f"price fixture {path} must be an object mapping ticker -> price history, "
            f"got {type(raw).__name__}"
        )

    prices: PriceHistories = {}
    for ticker, history in raw.items():
        if not isinstance(history, list):
            raise ScreenError(
                f"price fixture {path}: {ticker} must map to a list of "
                f"{{date, close}} points, got {type(history).__name__}"
            )
        points = []
        for point in history:
            if not isinstance(point, dict) or "date" not in point or "close" not in point:
                raise ScreenError(
                    f"price fixture {path}: {ticker} has a point that is not "
                    f'{{"date": ..., "close": ...}}: {point!r}'
                )
            try:
                date = dt.date.fromisoformat(str(point["date"]))
            except ValueError:
                raise ScreenError(
                    f"price fixture {path}: {ticker} has an unparseable date "
                    f"{point['date']!r} (expected YYYY-MM-DD)"
                ) from None
            close = point["close"]
            points.append((date, float(close) if isinstance(close, (int, float)) else math.nan))
        prices[str(ticker)] = points
    return prices


def fetch_constituents(index: Index) -> list[str]:
    """Scrape the index's constituent tickers, normalised for the price source."""
    import io

    import pandas as pd
    import requests

    try:
        response = requests.get(index.url, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ScreenError(
            f"could not fetch {index.label} constituents from {index.url}: {exc}"
        ) from exc

    try:
        tables = pd.read_html(io.StringIO(response.text))
    except ValueError as exc:
        raise ScreenError(
            f"no tables found on {index.url} -- the page layout changed ({exc})"
        ) from exc

    for table in tables:
        for column in index.symbol_columns:
            if column not in table.columns:
                continue
            symbols = dedupe(normalise_ticker(value) for value in table[column])
            if len(symbols) >= index.min_constituents:
                return symbols

    raise ScreenError(
        f"could not read at least {index.min_constituents} {index.label} constituents from "
        f"{index.url} -- expected a table with a {' or '.join(index.symbol_columns)} column; "
        f"the page layout has probably changed"
    )


def normalise_ticker(value: object) -> str:
    """Wikipedia spells class shares 'BRK.B'; Yahoo wants 'BRK-B'."""
    symbol = str(value).strip().upper().replace(".", "-")
    return "" if " " in symbol or symbol in {"", "NAN", "NONE"} else symbol


def dedupe(symbols) -> list[str]:
    return list(dict.fromkeys(symbol for symbol in symbols if symbol))


def download_prices(tickers: list[str], years: int) -> PriceHistories:
    """Batch-download split/dividend-adjusted daily closes for the lookback window."""
    import pandas as pd
    import yfinance as yf

    end = dt.date.today()
    start = end - dt.timedelta(days=round(years * DAYS_PER_YEAR))
    prices: PriceHistories = {}

    for batch_start in range(0, len(tickers), 100):
        batch = tickers[batch_start : batch_start + 100]
        try:
            frame = yf.download(
                batch,
                start=start.isoformat(),
                end=(end + dt.timedelta(days=1)).isoformat(),
                interval="1d",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
        except Exception as exc:  # yfinance raises a wide and undocumented range
            raise ScreenError(
                f"yfinance download failed for {len(batch)} tickers "
                f"({batch[0]}..{batch[-1]}): {type(exc).__name__}: {exc}"
            ) from exc

        if frame is None or frame.empty or "Close" not in frame:
            raise ScreenError(
                f"yfinance returned no price data at all for {len(batch)} tickers "
                f"({batch[0]}..{batch[-1]}) between {start} and {end} -- "
                f"Yahoo is likely rate-limiting or has changed its API"
            )

        closes = frame["Close"]
        if isinstance(closes, pd.Series):
            closes = closes.to_frame(name=batch[0])
        for ticker in closes.columns:
            column = closes[ticker].dropna()
            prices[str(ticker)] = [(stamp.date(), float(close)) for stamp, close in column.items()]

    # A ticker yfinance returned nothing for still belongs to the universe. Give it an
    # empty history so it flows through the normal exclusion path and lands in the
    # document's `excluded` list -- otherwise it disappears silently and the universe
    # count quietly shrinks to whatever Yahoo felt like sending.
    for ticker in tickers:
        prices.setdefault(ticker, [])
    return prices


def screen(prices: PriceHistories, scan_worst: int, deep_dive: int, years: int) -> dict:
    """Rank tickers worst-first, take the scan set, and pick the panel's deep-dive set."""
    if not prices:
        raise ScreenError("no tickers to screen")

    candidates: list[Candidate] = []
    excluded: list[dict] = []
    for ticker, history in prices.items():
        try:
            candidates.append(compute_candidate(ticker, history, years))
        except InsufficientHistory as exc:
            excluded.append({"ticker": exc.ticker, "reason": exc.reason})

    if not candidates:
        reasons = "; ".join(f"{entry['ticker']}: {entry['reason']}" for entry in excluded[:3])
        raise ScreenError(
            f"no usable price history for any of the {len(prices)} tickers in the universe "
            f"-- the price source returned nothing computable (first few reasons: {reasons})"
        )

    # Worst first; ticker breaks ties so the ordering is stable across runs.
    candidates.sort(key=lambda c: (c.cagr, c.ticker))
    scan_set = candidates[:scan_worst]

    # The panel gets the K worst hard hits and nothing else. Near-misses are reported
    # but never padded in: they have not met the user's bar, so analysing them would
    # spend agent budget on stocks the screen already answered (SPEC.md, "Deep-dive set").
    deep_dive_set = [c.ticker for c in scan_set if c.hard_hit][:deep_dive]

    return {
        "candidates": [c.as_dict(rank) for rank, c in enumerate(scan_set, start=1)],
        "deep_dive_set": deep_dive_set,
        "excluded": excluded,
        "summary": {
            "universe_size": len(prices),
            "priced": len(candidates),
            "excluded_count": len(excluded),
            "scanned": len(scan_set),
            "hard_hit_count": sum(1 for c in scan_set if c.hard_hit),
            "near_miss_count": sum(1 for c in scan_set if not c.hard_hit),
            "deep_dive_count": len(deep_dive_set),
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="screen.py",
        description="Rank an index's constituents by lookback CAGR, worst first.",
    )
    parser.add_argument("--index", default="sp500", help="index universe to screen")
    parser.add_argument("--years", type=int, default=5, help="lookback window in years")
    parser.add_argument(
        "--scan-worst", type=int, default=100, help="size of the scan set (worst N)"
    )
    parser.add_argument(
        "--deep-dive",
        type=int,
        default=10,
        help="how many candidates the panel will analyse; recorded, not used here",
    )
    parser.add_argument(
        "--price-fixture",
        type=Path,
        help="offline price history to screen instead of downloading (test seam)",
    )
    parser.add_argument("--output", type=Path, help="write the JSON here instead of stdout")
    return parser.parse_args(argv)


def validate(args: argparse.Namespace) -> None:
    for flag, value in (
        ("--years", args.years),
        ("--scan-worst", args.scan_worst),
        ("--deep-dive", args.deep_dive),
    ):
        if value < 1:
            raise ScreenError(f"{flag} must be at least 1, got {value}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        validate(args)
        index = resolve_index(args.index)
        if args.price_fixture:
            prices = load_fixture(args.price_fixture)
            source = f"fixture:{args.price_fixture.name}"
        else:
            constituents = fetch_constituents(index)
            print(
                f"screening {len(constituents)} {index.label} constituents over {args.years}y...",
                file=sys.stderr,
            )
            prices = download_prices(constituents, args.years)
            source = "yfinance"

        document = {
            "parameters": {
                "index": index.key,
                "years": args.years,
                "scan_worst": args.scan_worst,
                "deep_dive": args.deep_dive,
            },
            "index_label": index.label,
            "price_source": source,
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "hard_hit_threshold": HARD_HIT_CAGR,
            **screen(prices, args.scan_worst, args.deep_dive, args.years),
        }
    except ScreenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    rendered = json.dumps(document, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
