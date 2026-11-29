# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""UK tax year from a calendar date. No desk or calculator imports."""

from __future__ import annotations

from datetime import date
from typing import Optional

from ..config import config


def tax_year_containing(day: date) -> int:
    """Ending year of the UK tax year that contains ``day``. 6 April 2026 is 2027."""
    start = (config.start_of_year_month, config.start_of_year_day)
    if (day.month, day.day) >= start:
        return day.year + 1
    return day.year


def tax_year_of_text(text: str) -> int:
    """Ending year for a ``YYYY-MM-DD`` prefix. Anything else uses today."""
    day = calendar_day(text[:10])
    return tax_year_containing(date.today() if day is None else day)


def calendar_day(text: str) -> Optional[date]:
    """A ``YYYY-MM-DD`` value, or None when the text is not a real date."""
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
        except ValueError:
            return None
    return None
