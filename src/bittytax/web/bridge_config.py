# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Static lines of the desk-to-Koinly bridge page, versioned by tax year.

Each line names what it explains, the HMRC crypto manual pages that support the desk's
treatment and who ruled it. A blank ``refs`` tuple means no manual page is cited; pages are
never guessed. Nothing here is a figure. Figures come live from the desk, and pound effects
only from the optional ``bridge-whatif.json`` file.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from .koinly_mirror import enabled

VERSION = "2026-12-04"
DEFAULT_WHO = "Tilly"

_SECTIONS: Tuple[Tuple[str, str], ...] = (
    ("A", "Tile definitions"),
    ("B", "Currency and prices"),
    ("C", "Untagged rows in Review"),
    ("D", "Improvements on Koinly, for Mark to decide: treatments ruled differently"),
    ("E", "Futures and perpetuals: income or capital"),
    ("F", "Unexplained remainder"),
)

_LINES: Tuple[Dict[str, Any], ...] = (
    {
        "id": "a-capital-gains",
        "section": "A",
        "title": "Capital gains",
        "detail": (
            "Gains less losses on disposals. The allowable cost of disposals (s104 / matched)"
            " is shown on its own line. SA108 boxes 13.1 to 13.5."
        ),
        "refs": (),
    },
    {
        "id": "a-income",
        "section": "A",
        "title": "Income",
        "detail": "Miscellaneous cryptoasset income. SA100 TR3 box 17.",
        "refs": (),
    },
    {
        "id": "a-costs",
        "section": "A",
        "title": "Costs & expenses",
        "detail": (
            "Fees and allowable expenses only, never the cost of tokens sold. Network fees on"
            " transfers are shown separately: each is already in gains as a small disposal of"
            " the fee token."
        ),
        "refs": (),
    },
    {
        "id": "a-other-gains",
        "section": "A",
        "title": "Other gains (futures, derivatives etc)",
        "detail": "Futures, derivatives and miscellaneous income. Kept apart from capital gains.",
        "refs": (),
    },
    {
        "id": "a-gifts",
        "section": "A",
        "title": "Gifts, donations & lost assets",
        "detail": (
            "Gift-Sent, Donation, Lost and Stolen rows only. Gifts received are acquisitions"
            " and are not counted."
        ),
        "refs": (),
    },
    {
        "id": "b-rate",
        "section": "B",
        "title": "US dollar to pound conversion",
        "detail": (
            "Koinly figures are signed off in US dollars. They are converted here at one stated"
            " rate, for comparison only. Indicative, not tax."
        ),
        "refs": (),
    },
    {
        "id": "b-pricing",
        "section": "B",
        "title": "Bank of England rate versus Koinly pricing",
        "detail": (
            "The desk uses the Bank of England rate rule Mark approved on 1 December 2026."
            " Koinly uses its own price sources."
        ),
        "refs": (),
    },
    {
        "id": "b-alt",
        "section": "B",
        "title": "ALT pricing",
        "detail": "Differences in how the desk and Koinly price ALT.",
        "refs": (),
    },
    {
        "id": "c-primary",
        "section": "C",
        "kind": "review_primary",
        "title": "Rows with no confirmed tag and a value",
        "detail": (
            "Rows still typed _Needs-Review with something sent out and a value above £0,"
            " in the tax year by UK date. This is the set the what-if runs count. Count and"
            " value only; no pound effect is estimated."
        ),
        "refs": (),
    },
    {
        "id": "c-queue",
        "section": "C",
        "kind": "untagged",
        "title": "Needs-your-tag queue",
        "detail": (
            "The desk's Review queue: unpaired outgoing rows with no tag. Count and value only."
        ),
        "refs": (),
    },
    {
        "id": "d-stakes",
        "section": "D",
        "title": "Cookie, DCK, CGPT and Decubate stakes and claims",
        "detail": (
            "Stakes and claims. Any excess over the principal returned is staking reward"
            " income; the tokens are pooled."
        ),
        "refs": ("CRYPTO61620", "CRYPTO61640", "CRYPTO21200", "CRYPTO22200"),
    },
    {
        "id": "d-cookie-lockups",
        "section": "D",
        "title": "Cookie lock-ups outside the campaign",
        "detail": (
            "COOKIE locked in staking outside the campaign stakes, measured apart from the"
            " campaign restatement on the line above."
        ),
        "refs": ("CRYPTO61620", "CRYPTO61640", "CRYPTO21200", "CRYPTO22200"),
    },
    {
        "id": "d-own-wallet",
        "section": "D",
        "title": "Own-wallet moves",
        "detail": "Moves between your own wallets are not disposals.",
        "refs": ("CRYPTO22100", "CRYPTO22110"),
    },
    {
        "id": "d-loans",
        "section": "D",
        "title": "Loans, repayments and collateral",
        "detail": "Lending, borrowing, repayments and collateral moves.",
        "refs": ("CRYPTO61630", "CRYPTO61650", "CRYPTO61676"),
    },
    {
        "id": "d-lp",
        "section": "D",
        "kind": "lp",
        "title": "LP add/remove, CRYPTO22150",
        "detail": (
            "Rows the Koinly import marks 'Koinly tag: Liquidity in' or 'Liquidity out'."
            " Received legs are typed Gift-Received and sent legs Spend. They stay listed here"
            " although the gifts tile no longer counts them."
        ),
        "refs": ("CRYPTO22150",),
    },
    {
        "id": "d-eesee",
        "section": "D",
        "title": "Eesee refunds",
        "detail": "A withdrawal followed by a refund deposit is not a disposal.",
        "refs": (),
    },
    {
        "id": "d-other-gains-box-17",
        "section": "D",
        "mirror_only": True,
        "title": "Koinly's futures and other gains stay in the SA108 crypto boxes",
        "detail": (
            'Decided by Mark on 5 December 2026 (08:59 UK): "Follow Koinly and keep the'
            ' futures and other gains in the capital gains boxes for 2024/25 and 2025/26."'
            " Koinly's treatment is kept: they stay in the SA108 crypto capital gains boxes."
            " The 1 December rule (SA100 box 17) is not applied to these two years."
        ),
        "refs": (),
        "status": "Decided by Mark, 5 Dec 2026: keep Koinly",
        "who": "Mark",
    },
    {
        "id": "d-buyback-cost-rate",
        "section": "D",
        "mirror_only": True,
        "title": "30-day matches: cost at the buy-back date's rate",
        "detail": (
            'Improvement on Koinly decided by Mark, 5 Dec 2026 (09:00 UK): "Use the buy-back'
            " date rate for the cost on 30-day matches, even though it raises my gains a"
            ' little." Rows Koinly marks "Bnb rule pool" convert cost at the Bank of England'
            " rate for Date Acquired. Same-day and section 104 rows, and all proceeds, keep the"
            " sale-date rate. This changes the capital gains figures."
        ),
        "refs": (),
        "status": "Decided by Mark, 5 Dec 2026: applied",
        "who": "Mark",
    },
    {
        "id": "d-zero-gift-received",
        "section": "D",
        "kind": "zero_gift_received",
        "title": "Zero-value untagged Gift-Received rows",
        "detail": "Count only. These rows carry no value, so there is no pound line.",
        "refs": (),
    },
    {
        "id": "e-futures",
        "section": "E",
        "title": "Futures and perpetuals",
        "detail": (
            "Rule Mark approved on 1 December 2026: an unrecognised exchange is miscellaneous"
            " income (SA100 box 17); a recognised or FCA-regulated one is capital (SA108"
            " boxes 14 to 22). Mark to decide."
        ),
        "refs": (),
        "status": "Mark to decide",
    },
    {
        "id": "e-futures-venues",
        "section": "E",
        "title": "Futures venues not in the desk records",
        "detail": (
            "Futures results from venues whose rows are not in the desk records, added as"
            " miscellaneous income in the Other gains tile. No capital effect."
        ),
        "refs": (),
    },
)


def sections() -> List[Tuple[str, str]]:
    """Section letters and titles, in page order."""
    return list(_SECTIONS)


def lines_for(year: int) -> List[Dict[str, Any]]:
    """The bridge lines for a tax year (ending year).

    A line marked ``mirror_only`` is listed only for the years that use the Koinly-mirror basis.
    """
    return [_line(item) for item in _LINES if enabled(year) or not item.get("mirror_only")]


def _line(item: Mapping[str, Any]) -> Dict[str, Any]:
    line = dict(item)
    line.setdefault("kind", "static")
    line.setdefault("who", DEFAULT_WHO)
    line.setdefault("status", "confirmed: false")
    line["refs"] = list(item.get("refs") or ())
    return line
