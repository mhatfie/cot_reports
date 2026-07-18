"""Fetch CFTC Legacy COT data from the official public-reporting API.

Design note (best practice): this pulls from the CFTC's Socrata API rather than
scraping Tradingster HTML. The API is the authoritative source, returns
structured JSON, and does not break when a third-party site changes its markup.
Tradingster is fine for eyeballing, but a scheduled script should never depend
on scraping someone else's page.

The CFTC Socrata dataset for the Legacy Futures-Only report is addressed by a
resource id. Defaults below are what the CFTC currently publishes; if the fetch
returns nothing, verify the resource id and field names (see README "Verifying
the data source") and adjust `LEGACY_FUTURES_ONLY_RESOURCE` / `FIELD_MAP`.

CFTC field names contain historical typos (e.g. "postions", "spead"). The
`_first_present` helper tolerates the known spelling variants so the script does
not silently break if the CFTC normalizes them later.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

# Socrata resource for "Commitments of Traders - Legacy Futures Only".
# Verify with: https://publicreporting.cftc.gov/  (Legacy Futures-Only dataset)
LEGACY_FUTURES_ONLY_RESOURCE = "6dca-aqww"
BASE_URL = "https://publicreporting.cftc.gov/resource"

# Map our internal field -> list of accepted CFTC column spellings (typo-safe).
FIELD_MAP: dict[str, list[str]] = {
    "report_date": ["report_date_as_yyyy_mm_dd"],
    "contract_code": ["cftc_contract_market_code"],
    "market_name": ["market_and_exchange_names"],
    "open_interest": ["open_interest_all"],
    "nc_long": ["noncomm_positions_long_all"],
    "nc_short": ["noncomm_positions_short_all"],
    "nc_spread": ["noncomm_postions_spread_all", "noncomm_positions_spread_all"],
    "comm_long": ["comm_positions_long_all"],
    "comm_short": ["comm_positions_short_all"],
    "nonrept_long": ["nonrept_positions_long_all"],
    "nonrept_short": ["nonrept_positions_short_all"],
    "traders_total": ["traders_tot_all"],
    "traders_nc_long": ["traders_noncomm_long_all"],
    "traders_nc_short": ["traders_noncomm_short_all"],
    "traders_nc_spread": ["traders_noncomm_spread_all"],
}


@dataclass(frozen=True)
class WeeklyReport:
    """One week of Legacy COT data for a single contract, Non-Commercial focus."""

    report_date: str          # ISO date, "YYYY-MM-DD"
    open_interest: int
    nc_long: int
    nc_short: int
    nc_spread: int
    comm_long: int
    comm_short: int
    nonrept_long: int
    nonrept_short: int
    traders_total: int | None
    traders_nc_long: int | None
    traders_nc_short: int | None
    traders_nc_spread: int | None

    @property
    def nc_net(self) -> int:
        return self.nc_long - self.nc_short

    @property
    def comm_net(self) -> int:
        return self.comm_long - self.comm_short

    @property
    def nonrept_net(self) -> int:
        return self.nonrept_long - self.nonrept_short

    def pct_of_oi(self, value: int) -> float:
        return round(100.0 * value / self.open_interest, 1) if self.open_interest else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_date": self.report_date,
            "open_interest": self.open_interest,
            "nc_long": self.nc_long,
            "nc_short": self.nc_short,
            "nc_spread": self.nc_spread,
            "comm_long": self.comm_long,
            "comm_short": self.comm_short,
            "nonrept_long": self.nonrept_long,
            "nonrept_short": self.nonrept_short,
            "traders_total": self.traders_total,
            "traders_nc_long": self.traders_nc_long,
            "traders_nc_short": self.traders_nc_short,
            "traders_nc_spread": self.traders_nc_spread,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "WeeklyReport":
        # Handle backwards compatibility: traders_nc_spread is optional for old JSON files
        d = dict(d)  # Don't mutate the input dict
        if "traders_nc_spread" not in d:
            d["traders_nc_spread"] = None
        return cls(**d)


class CFTCError(RuntimeError):
    pass


def _first_present(row: dict[str, Any], keys: list[str]) -> Any:
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def _to_int(value: Any) -> int:
    if value is None:
        return 0
    # CFTC numbers arrive as strings, sometimes with decimals.
    return int(round(float(value)))


def _to_opt_int(value: Any) -> int | None:
    return None if value in (None, "") else _to_int(value)


def _parse_row(row: dict[str, Any]) -> WeeklyReport:
    def field(name: str) -> Any:
        return _first_present(row, FIELD_MAP[name])

    raw_date = field("report_date") or ""
    # Socrata returns e.g. "2026-07-14T00:00:00.000"; keep the date part only.
    report_date = str(raw_date)[:10]
    # Validate ISO date format (YYYY-MM-DD) to catch format changes early.
    if len(report_date) != 10 or report_date[4] != '-' or report_date[7] != '-':
        raise ValueError(f"Invalid date format: {raw_date} (expected YYYY-MM-DD)")

    return WeeklyReport(
        report_date=report_date,
        open_interest=_to_int(field("open_interest")),
        nc_long=_to_int(field("nc_long")),
        nc_short=_to_int(field("nc_short")),
        nc_spread=_to_int(field("nc_spread")),
        comm_long=_to_int(field("comm_long")),
        comm_short=_to_int(field("comm_short")),
        nonrept_long=_to_int(field("nonrept_long")),
        nonrept_short=_to_int(field("nonrept_short")),
        traders_total=_to_opt_int(field("traders_total")),
        traders_nc_long=_to_opt_int(field("traders_nc_long")),
        traders_nc_short=_to_opt_int(field("traders_nc_short")),
        traders_nc_spread=_to_opt_int(field("traders_nc_spread")),
    )


def fetch_recent(cftc_code: str, limit: int = 12, timeout: int = 30) -> list[WeeklyReport]:
    """Return up to `limit` most-recent weekly reports for a contract, oldest first.

    Raises CFTCError on network failure or an empty/unexpected response so the
    caller can decide how to handle it rather than silently producing a blank
    report.
    """
    url = f"{BASE_URL}/{LEGACY_FUTURES_ONLY_RESOURCE}.json"
    params = {
        "cftc_contract_market_code": cftc_code,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": str(limit),
    }
    try:
        resp = requests.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise CFTCError(f"Network error fetching {cftc_code}: {exc}") from exc

    try:
        rows = resp.json()
    except ValueError as exc:
        raise CFTCError(f"Non-JSON response for {cftc_code}: {exc}") from exc

    if not rows:
        raise CFTCError(
            f"No rows returned for contract {cftc_code}. "
            f"Verify the resource id ({LEGACY_FUTURES_ONLY_RESOURCE}) and that "
            f"the code is correct. See README 'Verifying the data source'."
        )

    try:
        reports = [_parse_row(r) for r in rows]
    except ValueError as exc:
        raise CFTCError(
            f"Failed to parse CFTC data for {cftc_code}: {exc}. "
            f"The API response format may have changed; check FIELD_MAP and date format."
        ) from exc
    # API gives newest first; return oldest-first for chart/series convenience.
    reports.sort(key=lambda r: r.report_date)
    return reports
