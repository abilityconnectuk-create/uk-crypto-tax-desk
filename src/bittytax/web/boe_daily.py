# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Bank of England daily USD to GBP rates for the Koinly-matching outputs.

The series is the Bank of England XUDLUSS spot rate. The rates file holds GBP per USD, one
line per day, with weekends and bank holidays carrying the previous business day. The desk
setting ``usd_gbp_rates_csv`` names the file; without it the copy in ``config/rates`` is used.
A day with no rate within the seven days back is reported and is never guessed.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .desk_settings import load_settings, rates_file_path, read_rates_file
from .errors import DeskError
from .rules import config_root

RATES_FILE = "boe-xudluss-usd-gbp.csv"
SOURCE = (
    "Bank of England XUDLUSS, spot exchange rate US dollar into sterling, daily "
    "(https://www.bankofengland.co.uk/boeapps/database/), GBP per US$1 = 1 / XUDLUSS"
)
LOOKBACK_DAYS = 7


class DailyRates:
    """Converts a US dollar amount to pounds at the rate for its own date.

    ``indicative`` is the one-rate-per-year figure kept as a cross-check, and is used only for
    an amount that has no date. Every day with no rate and every undated amount is recorded.
    """

    def __init__(self, rates: Dict[str, Decimal], indicative: Optional[Decimal] = None) -> None:
        self.rates = rates
        self.indicative = indicative
        self.missing: List[Tuple[str, Decimal]] = []
        self.undated: List[Tuple[str, Decimal]] = []
        self.dated_rows = 0
        self.approximate: List[Tuple[str, str]] = []
        self.buyback_rows = 0
        self.buyback_change = Decimal(0)
        self.buyback_no_rate: List[str] = []

    def rate_on(self, day: str) -> Optional[Decimal]:
        """The rate on the day, or on the nearest earlier business day within seven days back."""
        text = str(day or "").strip()[:10]
        try:
            start = date.fromisoformat(text)
        except ValueError:
            return None
        for offset in range(LOOKBACK_DAYS + 1):
            found = self.rates.get((start - timedelta(days=offset)).isoformat())
            if found is not None:
                return found
        return None

    def convert(self, usd: Decimal, day: str) -> Decimal:
        """Pounds for the amount on that day. With no rate it is zero and is recorded."""
        if usd == 0:
            return Decimal(0)
        rate = self.rate_on(day)
        if rate is None:
            self.missing.append((str(day or "")[:10], usd))
            return Decimal(0)
        return usd * rate

    def convert_row(self, label: str, row: Mapping[str, Any]) -> Decimal:
        """Pounds for one dated row of an adjustment, counted as exact or approximate.

        A row marked ``approximate`` carries a period-end date rather than its own date; it is
        converted at that date's rate and listed so the output can say so. A row with no date
        is left out and recorded as missing, never guessed.
        """
        usd = _amount(row.get("usd"))
        day = str(row.get("date") or "")
        if row.get("approximate"):
            self.approximate.append((label, day[:10]))
        else:
            self.dated_rows += 1
        return self.convert(usd, day)

    def convert_buyback(self, usd: Decimal, sold: str, acquired: str) -> Decimal:
        """Pounds for a 30-day match cost at the buy-back date's rate.

        With no rate for the buy-back date (or no date), the sale-date rate is used and the
        row is recorded. The change in pounds against the sale-date rate is totalled.
        """
        at_sale = self.rate_on(sold)
        at_buy = self.rate_on(acquired)
        if at_sale is None:
            return self.convert(usd, sold)
        if at_buy is None:
            self.buyback_no_rate.append(str(acquired or "")[:10] or "no date")
            return usd * at_sale
        self.buyback_rows += 1
        self.buyback_change += usd * (at_buy - at_sale)
        return usd * at_buy

    def convert_undated(self, label: str, usd: Decimal) -> Decimal:
        """Pounds for an amount with no date, at the indicative rate, and recorded."""
        self.undated.append((label, usd))
        return usd * self.indicative if self.indicative is not None else Decimal(0)

    def report(self) -> Dict[str, object]:
        """What could not be converted at a daily rate."""
        return {
            "missing_days": sorted({day for day, _usd in self.missing}),
            "missing_rows": len(self.missing),
            "missing_usd": sum((usd for _day, usd in self.missing), Decimal(0)),
            "undated": [label for label, _usd in self.undated],
            "dated_rows": self.dated_rows,
            "approximate": [f"{label} ({day})" for label, day in self.approximate],
            "buyback_rows": self.buyback_rows,
            "buyback_change": self.buyback_change,
            "buyback_no_rate": sorted(set(self.buyback_no_rate)),
        }


def load_rates(root: Path) -> Tuple[Dict[str, Decimal], str]:
    """The daily rates and the path they came from. Empty when no file can be read."""
    text = str(load_settings(root).get("usd_gbp_rates_csv") or "")
    candidates = [rates_file_path(root, text)] if text else []
    candidates.append(config_root() / "rates" / RATES_FILE)
    for path in candidates:
        try:
            rates = read_rates_file(path)
        except DeskError:
            continue
        if rates:
            return rates, str(path)
    return {}, ""


def _amount(value: Any) -> Decimal:
    try:
        return Decimal(str(value).replace(",", "").strip() or "0")
    except ArithmeticError:
        return Decimal(0)
