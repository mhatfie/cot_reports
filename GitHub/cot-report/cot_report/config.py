"""Contract configuration for the COT report generator.

Add or remove pairs here. Each entry maps a short slug (used in filenames and
CLI arguments) to the CFTC contract metadata needed to fetch and label it.

The `inverted` flag matters for currency futures quoted against USD. The CME
yen contract is denominated in yen, so a net-SHORT yen futures position is a
bullish USD/JPY bet. Setting `inverted=True` drives the explanatory banner in
the rendered report; it does NOT transform the raw numbers (those are always
reported as the CFTC publishes them, in contract terms).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Contract:
    slug: str                 # used in CLI + output filenames, e.g. "eurusd"
    cftc_code: str            # CFTC contract market code, e.g. "099741"
    display_pair: str         # human label, e.g. "EUR/USD"
    futures_label: str        # CME contract label, e.g. "CME EUR FX"
    contract_size: str        # e.g. "EUR 125,000"
    inverted: bool = False    # True when net-short futures == bullish for the pair

    @property
    def net_note(self) -> str:
        """Short interpretation hint shown in the report header."""
        if self.inverted:
            return (
                f"Contract is denominated in the base currency, so positioning "
                f"is inverted relative to {self.display_pair}: net short futures "
                f"= bullish {self.display_pair}."
            )
        return (
            f"Net long futures = bullish {self.display_pair}; "
            f"net short = bearish."
        )


# Registry of tracked contracts. Extend this list to add pairs.
CONTRACTS: dict[str, Contract] = {
    "eurusd": Contract(
        slug="eurusd",
        cftc_code="099741",
        display_pair="EUR/USD",
        futures_label="CME EUR FX",
        contract_size="EUR 125,000",
        inverted=False,
    ),
    "usdjpy": Contract(
        slug="usdjpy",
        cftc_code="097741",
        display_pair="USD/JPY",
        futures_label="CME Japanese Yen",
        contract_size="JPY 12,500,000",
        inverted=True,
    ),
}


def get_contract(slug: str) -> Contract:
    try:
        return CONTRACTS[slug]
    except KeyError:
        valid = ", ".join(sorted(CONTRACTS))
        raise SystemExit(f"Unknown pair '{slug}'. Known pairs: {valid}")
