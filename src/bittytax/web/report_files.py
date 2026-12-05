# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Downloadable UK tax reports. Other gains stay out of the capital gains file."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..config import config
from . import koinly_reports as mirror_out
from .complete_report import complete_csv as _complete_csv
from .complete_report import complete_lines as _complete_plain_lines
from .complete_report import complete_report as _complete_view
from .complete_report import complete_table as _complete_table_view
from .disposal_match import matching_rule
from .errors import DeskError
from .futures import build_report as futures_report
from .income_schedule import build_schedule
from .loss_ledgers import bucket_for
from .report_io import (
    in_span,
    money,
    note_list,
    pence,
    render_pdf,
    table_csv,
    table_xlsx,
)
from .sa108 import grouped_crypto_boxes, method_statement_text, sa108_view
from .taxyear import tax_year_containing

NEEDED: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("capital-gains", "Capital gains", ("csv", "xlsx")),
    ("income", "Income", ("csv", "xlsx")),
    ("other-gains", "Other gains", ("csv", "xlsx")),
    ("gifts", "Gifts, donations and lost", ("csv", "xlsx")),
    ("holdings", "Beginning and end of year holdings", ("csv", "xlsx")),
)
OPTIONAL: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("hmrc-summary", "HMRC summary", ("pdf",)),
    ("complete", "Complete tax report", ("pdf", "csv")),
    ("expenses", "Expenses", ("csv", "xlsx")),
    ("highest-balance", "Highest balance", ("csv", "xlsx")),
    ("buy-sell", "Buy and sell", ("csv", "xlsx")),
    ("ledger-balance", "Ledger balance", ("csv", "xlsx")),
    ("wallet-balances", "Balances per wallet", ("pdf",)),
    ("transactions", "Transaction history", ("csv", "xlsx")),
)
DOWNLOADS = NEEDED + OPTIONAL
_RULE = {
    "same day": "same-day",
    "next 30 days": "30-day",
    "section 104 pool": "s104",
}
_SEPARATE = "Kept separate from capital gains."
_NOT_DISPOSED = "Lost and stolen tokens are not a disposal."
_CG_HEADERS = (
    "date",
    "asset",
    "quantity",
    "proceeds",
    "cost",
    "fees",
    "gain",
    "matching",
    "box",
    "box_amount",
)


def catalogue() -> List[Dict[str, Any]]:
    """Needed reports first, then the optional ones."""
    rows = []
    for slug, title, formats in NEEDED:
        rows.append({"slug": slug, "title": title, "formats": list(formats), "needed": True})
    for slug, title, formats in OPTIONAL:
        rows.append({"slug": slug, "title": title, "formats": list(formats), "needed": False})
    return rows


def known_slug(slug: str) -> bool:
    return any(item[0] == slug for item in DOWNLOADS)


def formats_for(slug: str) -> Tuple[str, ...]:
    for item in DOWNLOADS:
        if item[0] == slug:
            return item[2]
    return ()


def load_bundle(
    desk: Any,
    start: date,
    end: date,
    year: int,
    report: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Rows and calculator output that fall inside the period.

    ``report`` is the calculator output already loaded for ``year``. The other
    years in a custom period are still read from the desk.
    """
    everything = desk.all_rows()
    rows = [row for row in everything if _row_in(row, start, end)]
    supplied: Dict[int, Mapping[str, Any]] = {}
    if isinstance(report, dict):
        supplied[year] = report
    disposals: List[Mapping[str, Any]] = []
    income_rows: List[Mapping[str, Any]] = []
    pools: Dict[str, Any] = {}
    for ending in _years_touched(start, end):
        found = supplied.get(ending)
        if found is None:
            found = _safe_report(desk, ending)
        if found is None:
            continue
        disposals.extend(_kept(found.get("disposals") or [], start, end))
        income = found.get("income") or {}
        income_rows.extend(_kept(income.get("rows") or [], start, end))
        if ending == year:
            pools = dict(found.get("pools") or {})
    return {
        "rows": rows,
        "disposals": [row for row in disposals if not _lost_disposal(row)],
        "income_rows": income_rows,
        "pools": pools,
        "start": start,
        "end": end,
        "year": year,
        "all_rows": everything,
        "valuation_method": method_statement_text(year),
    }


def with_mirror(bundle: Mapping[str, Any], root: Any) -> Dict[str, Any]:
    """The bundle with the Koinly-matching rows for a whole 2024-25 or 2025-26 tax year.

    Only the outputs Mark switched read ``mirror``: the SA108 and TR3 totals, the capital
    gains, income, other gains, gifts and expenses reports, the HMRC summary and the complete
    report. Any other period, a missing Koinly pack or a missing rate keeps the desk engine.
    """
    copy = dict(bundle)
    year = int(bundle.get("year") or 0)
    if root is None or (bundle.get("start"), bundle.get("end")) != period_bounds(year):
        return copy
    mirror = mirror_out.mirror_data(Path(root), year)
    if mirror is None:
        return copy
    copy["mirror"] = mirror
    copy["disposals"] = list(mirror["disposals"])
    copy["valuation_method"] = mirror["method"]
    return copy


def bundle_figures(bundle: Mapping[str, Any]) -> Dict[str, str]:
    """The five tiles. Other gains are not added to capital gains."""
    capital = sum((money(row.get("gain")) for row in bundle.get("disposals") or []), Decimal(0))
    other_rows = _other_lines(bundle)
    other = sum((money(row.get("amount")) for row in other_rows), Decimal(0))
    income = sum((money(row.get("amount")) for row in _income_lines(bundle)), Decimal(0))
    costs = _costs(bundle)
    gifts = sum(
        (
            money(row[3])
            for row in _gift_rows(bundle)
            if row[2] in {"gift", "donation", "lost", "stolen"}
        ),
        Decimal(0),
    )
    return {
        "capital_gains": pence(capital),
        "other_gains": pence(other),
        "income": pence(income),
        "costs": pence(costs),
        "gifts": pence(gifts),
    }


def render_download(slug: str, fmt: str, bundle: Mapping[str, Any], root: Any = None) -> bytes:
    """CSV, spreadsheet or PDF bytes for one report."""
    if fmt not in formats_for(slug):
        raise DeskError("That report is not available in that format.")
    if fmt == "pdf":
        return render_pdf(pdf_lines(slug, bundle))
    text = render_csv(slug, bundle)
    if slug == "transactions" and root is not None:
        _save_enquiry(root, int(bundle["year"]), text)
    if fmt == "csv":
        return text.encode("utf-8")
    table = build_table(slug, bundle)
    return table_xlsx(table["headers"], table["rows"], table["notes"])


def render_csv(slug: str, bundle: Mapping[str, Any]) -> str:
    table = build_table(slug, bundle)
    return table_csv(table["headers"], table["rows"], table["notes"])


def build_table(slug: str, bundle: Mapping[str, Any]) -> Dict[str, Any]:
    """One report as headers, rows and the unconfirmed notes."""
    builder = _BUILDERS.get(slug)
    if builder is None:
        raise DeskError("That report is not on this desk.")
    headers, rows, extra = builder(bundle)
    if bundle.get("mirror") and slug not in _MIRRORED:
        extra = [mirror_out.ENGINE] + list(extra)
    return {
        "slug": slug,
        "headers": headers,
        "rows": rows,
        "notes": note_list(int(bundle.get("year") or 0), extra),
    }


def pdf_lines(slug: str, bundle: Mapping[str, Any]) -> List[str]:
    """Lines for a PDF, including the unconfirmed banner."""
    year = int(bundle.get("year") or 0)
    if slug == "hmrc-summary":
        return _hmrc_lines(bundle)
    if slug == "complete":
        return _complete_lines(bundle)
    if slug == "wallet-balances":
        return _wallet_lines(bundle)
    table = build_table(slug, bundle)
    lines = list(table["notes"])
    lines.append(slug)
    lines.append(", ".join(table["headers"]))
    for row in table["rows"]:
        lines.append(" | ".join(str(cell) for cell in row))
    if not lines:
        lines = note_list(year)
    return lines


def gains_by_month(bundle: Mapping[str, Any]) -> List[Tuple[str, Decimal]]:
    """Net capital gain for each month in the period. Other gains are left out."""
    start = bundle["start"]
    end = bundle["end"]
    totals = {key: Decimal(0) for key in _month_keys(start, end)}
    for row in bundle.get("disposals") or []:
        day = str(row.get("date_iso") or row.get("date") or "")
        if not in_span(day, start, end):
            continue
        key = day[:7]
        if key in totals:
            totals[key] += money(row.get("gain"))
    return [(key, totals[key]) for key in sorted(totals)]


def _capital(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    if bundle.get("mirror"):
        return mirror_out.capital_table(bundle["mirror"])
    rows = []
    for row in bundle.get("disposals") or []:
        rule = str(row.get("matching_rule") or matching_rule(str(row.get("disposal_type") or "")))
        rows.append(
            [
                str(row.get("date_iso") or row.get("date") or ""),
                str(row.get("asset") or ""),
                str(row.get("quantity") or ""),
                str(row.get("proceeds") or ""),
                str(row.get("cost") or ""),
                str(row.get("fees") or ""),
                str(row.get("gain") or ""),
                _RULE.get(rule, rule),
                "",
                "",
            ]
        )
    for box, label, amount in _sa108_totals(bundle):
        rows.append(["total", label, "", "", "", "", "", "", box, amount])
    return list(_CG_HEADERS), rows, ["Matched by same-day, 30-day or section 104."]


def _income(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    if bundle.get("mirror"):
        return mirror_out.income_table(bundle["mirror"])
    headers = ["date", "asset", "tag", "amount", "expenses", "tr3_box", "description"]
    rows = []
    total = Decimal(0)
    expenses = Decimal(0)
    for line in _income_lines(bundle):
        amount = money(line.get("amount"))
        fee = money(line.get("expenses") or line.get("fees"))
        total += amount
        expenses += fee
        rows.append(
            [
                str(line.get("date") or ""),
                str(line.get("asset") or ""),
                str(line.get("category") or line.get("tag") or line.get("income_type") or ""),
                pence(amount),
                pence(fee),
                "17",
                "Cryptoasset miscellaneous income",
            ]
        )
    rows.append(["total", "", "", pence(total), pence(expenses), "17", "Box 17 income"])
    rows.append(["total", "", "", pence(expenses), "", "18", "Box 18 expenses"])
    rows.append(["total", "", "", "", "", "21", "Cryptoasset miscellaneous income"])
    rows.append(["total", "", "", "", "", "", "Allowance elected: no. ACCOUNTANT. Unconfirmed."])
    return headers, rows, ["Income is SA100 TR3. It is not part of SA108."]


def _other(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    if bundle.get("mirror"):
        return mirror_out.other_table(bundle["mirror"])
    headers = ["date", "asset", "kind", "amount", "capital_gains", "note"]
    rows = []
    for line in _other_lines(bundle):
        rows.append(
            [
                str(line.get("date") or ""),
                str(line.get("asset") or ""),
                str(line.get("kind") or ""),
                str(line.get("amount") or ""),
                "no",
                _SEPARATE,
            ]
        )
    return headers, rows, [_SEPARATE, "Futures and miscellaneous income are not capital gains."]


def _gifts(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    if bundle.get("mirror"):
        return mirror_out.gifts_table(bundle["mirror"])
    headers = ["date", "asset", "kind", "value", "disposed", "note"]
    return headers, _gift_rows(bundle), [_NOT_DISPOSED]


def _holdings(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["point", "as_of", "asset", "quantity", "pooled_cost", "fees", "section_104_cost"]
    pools = bundle.get("pools") or {}
    if pools.get("start") or pools.get("end"):
        rows = _pool_side(
            "beginning", str(pools.get("start_as_of") or ""), pools.get("start") or []
        )
        rows += _pool_side("end", str(pools.get("end_as_of") or ""), pools.get("end") or [])
    else:
        rows = _pools_from_rows(bundle)
    return headers, rows, ["Section 104 pool cost is the pooled cost plus fees."]


def _expenses(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    if bundle.get("mirror"):
        return mirror_out.costs_table(bundle["mirror"])
    headers = ["date", "asset", "wallet", "amount", "note"]
    rows = []
    for row in bundle.get("rows") or []:
        fee = money(row.get("fee_value") or row.get("fees"))
        kind = str(row.get("type") or "").casefold()
        if fee <= 0 and "fee" not in kind:
            continue
        rows.append(
            [
                _day(row),
                str(row.get("fee_asset") or row.get("asset") or ""),
                str(row.get("wallet") or ""),
                pence(fee),
                str(row.get("note") or ""),
            ]
        )
    return headers, rows, []


def _highest(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["asset", "quantity", "value", "date"]
    best: Dict[str, Dict[str, Any]] = {}
    running: Dict[str, Dict[str, Decimal]] = {}
    for row in _sorted_rows(bundle.get("all_rows") or bundle.get("rows") or []):
        if not _row_in(row, bundle["start"], bundle["end"]):
            continue
        _apply_value(running, row)
        for asset, state in running.items():
            current = best.get(asset)
            if current is None or state["value"] > current["value"]:
                best[asset] = {
                    "quantity": state["quantity"],
                    "value": state["value"],
                    "date": _day(row),
                }
    rows = [
        [asset, f"{item['quantity']}", pence(item["value"]), item["date"]]
        for asset, item in sorted(best.items())
    ]
    return headers, rows, ["Highest ledger value in the period. This is not a market price."]


def _buy_sell(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "side", "asset", "quantity", "value", "wallet"]
    rows = []
    for row in bundle.get("rows") or []:
        kind = str(row.get("type") or "")
        if kind not in {"Buy", "Sell", "Trade"}:
            continue
        if row.get("buy_asset"):
            rows.append(
                [
                    _day(row),
                    "buy",
                    str(row.get("buy_asset")),
                    str(row.get("buy_quantity") or ""),
                    str(row.get("buy_value") or ""),
                    str(row.get("wallet") or ""),
                ]
            )
        if row.get("sell_asset"):
            rows.append(
                [
                    _day(row),
                    "sell",
                    str(row.get("sell_asset")),
                    str(row.get("sell_quantity") or ""),
                    str(row.get("sell_value") or ""),
                    str(row.get("wallet") or ""),
                ]
            )
    return headers, rows, []


def _ledger(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "asset", "quantity", "cost", "wallet", "kind"]
    pools: Dict[str, Dict[str, Decimal]] = {}
    rows = []
    for row in _sorted_rows(bundle.get("rows") or []):
        _apply_pool(pools, row)
        kind = str(row.get("type") or "")
        for asset in _touched(row):
            state = pools.get(asset) or {"quantity": Decimal(0), "cost": Decimal(0)}
            rows.append(
                [
                    _day(row),
                    asset,
                    f"{state['quantity']}",
                    pence(state["cost"]),
                    str(row.get("wallet") or ""),
                    kind,
                ]
            )
    return headers, rows, ["Running section 104 quantity and cost."]


def _transactions(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "type", "asset", "quantity", "value", "wallet", "note", "tag"]
    rows = []
    for row in _sorted_rows(bundle.get("rows") or []):
        asset = str(row.get("buy_asset") or row.get("sell_asset") or row.get("asset") or "")
        quantity = str(row.get("buy_quantity") or row.get("sell_quantity") or "")
        value = str(row.get("buy_value") or row.get("sell_value") or "")
        rows.append(
            [
                _day(row),
                str(row.get("type") or ""),
                asset,
                quantity,
                value,
                str(row.get("wallet") or ""),
                str(row.get("note") or ""),
                str(row.get("tag") or ""),
            ]
        )
    return headers, rows, ["Enquiry record of the transactions in this period."]


_BUILDERS = {
    "capital-gains": _capital,
    "income": _income,
    "other-gains": _other,
    "gifts": _gifts,
    "holdings": _holdings,
    "expenses": _expenses,
    "highest-balance": _highest,
    "buy-sell": _buy_sell,
    "ledger-balance": _ledger,
    "transactions": _transactions,
}


def _hmrc_lines(bundle: Mapping[str, Any]) -> List[str]:
    if bundle.get("mirror"):
        return mirror_out.hmrc_lines(bundle["mirror"], note_list(int(bundle.get("year") or 0)))
    lines = note_list(int(bundle.get("year") or 0), ["HMRC summary. SA108 and TR3."])
    for box, label, amount in _sa108_totals(bundle):
        lines.append(f"SA108 box {box} {label}: {amount}")
    income = _income_lines(bundle)
    gross = sum((money(row.get("amount")) for row in income), Decimal(0))
    fees = sum((money(row.get("expenses") or row.get("fees")) for row in income), Decimal(0))
    lines.append(f"TR3 box 17 income: {pence(gross)}")
    lines.append(f"TR3 box 18 expenses: {pence(fees)}")
    lines.append("TR3 box 21: Cryptoasset miscellaneous income")
    lines.append("Allowance elected: no. ACCOUNTANT. Unconfirmed.")
    lines.append(_SEPARATE)
    return lines


def _complete_args(
    bundle: Mapping[str, Any],
) -> Tuple[
    Sequence[Sequence[str]],
    Sequence[Mapping[str, Any]],
    Sequence[Mapping[str, Any]],
]:
    return sa108_totals(bundle), income_lines(bundle), other_gain_lines(bundle)


def complete_report(bundle: Mapping[str, Any]) -> Dict[str, Any]:
    """Koinly-style complete tax report. Figures come from the existing desk reports."""
    sa108, income, other = _complete_args(bundle)
    return _complete_view(bundle, sa108, income, other)


def complete_lines(bundle: Mapping[str, Any]) -> List[str]:
    """Plain lines for the complete tax report PDF."""
    sa108, income, other = _complete_args(bundle)
    return _complete_plain_lines(bundle, sa108, income, other)


def complete_csv(bundle: Mapping[str, Any]) -> str:
    """CSV for the complete tax report."""
    sa108, income, other = _complete_args(bundle)
    return _complete_csv(bundle, sa108, income, other)


def _complete_lines(bundle: Mapping[str, Any]) -> List[str]:
    return complete_lines(bundle)


def _complete(bundle: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    sa108, income, other = _complete_args(bundle)
    table = _complete_table_view(bundle, sa108, income, other)
    return list(table["headers"]), list(table["rows"]), list(table.get("extra") or [])


_BUILDERS["complete"] = _complete
_MIRRORED = {"capital-gains", "income", "other-gains", "gifts", "expenses", "complete"}


def _wallet_lines(bundle: Mapping[str, Any]) -> List[str]:
    lines = note_list(int(bundle.get("year") or 0), ["Balances per wallet."])
    pools: Dict[Tuple[str, str], Decimal] = {}
    for row in _sorted_rows(bundle.get("all_rows") or []):
        if (
            not _row_in(row, bundle["start"], bundle["end"])
            and _day(row) > bundle["end"].isoformat()
        ):
            continue
        wallet = str(row.get("wallet") or "wallet")
        if _is_lost(row):
            continue
        buy = str(row.get("buy_asset") or "")
        sell = str(row.get("sell_asset") or "")
        if buy:
            key = (wallet, buy)
            pools[key] = pools.get(key, Decimal(0)) + money(row.get("buy_quantity"))
        if sell:
            key = (wallet, sell)
            pools[key] = pools.get(key, Decimal(0)) - money(row.get("sell_quantity"))
    for (wallet, asset), quantity in sorted(pools.items()):
        if quantity == 0:
            continue
        lines.append(f"{wallet} {asset} {quantity}")
    if len(lines) <= 2:
        lines.append("No wallet balance in this period.")
    return lines


def _sa108_totals(bundle: Mapping[str, Any]) -> List[Tuple[str, str, str]]:
    if bundle.get("mirror"):
        return mirror_out.sa108_totals(bundle["mirror"])
    disposals = list(bundle.get("disposals") or [])
    report = {"summary": _summary_from(disposals), "disposals": disposals}
    view = sa108_view(report, int(bundle.get("year") or 0))
    wanted = {
        "13.1": "Number of disposals",
        "13.2": "Disposal proceeds",
        "13.3": "Allowable costs",
        "13.4": "Gains",
        "13.5": "Losses",
    }
    if view is not None:
        found = []
        for box in view.get("boxes") or []:
            number = str(box.get("box") or "")
            if number in wanted and str(box.get("value") or ""):
                found.append((number, wanted[number], str(box.get("value"))))
        if found:
            return found
    grouped = grouped_crypto_boxes(disposals)
    proceeds = sum((money(row.get("proceeds")) for row in disposals), Decimal(0))
    costs = sum((money(row.get("cost")) + money(row.get("fees")) for row in disposals), Decimal(0))
    if grouped is not None:
        return [
            ("13.1", wanted["13.1"], grouped["count"]),
            ("13.2", wanted["13.2"], pence(proceeds)),
            ("13.3", wanted["13.3"], pence(costs)),
            ("13.4", wanted["13.4"], grouped["gains"]),
            ("13.5", wanted["13.5"], grouped["losses"]),
        ]
    gains = Decimal(0)
    losses = Decimal(0)
    for row in disposals:
        gain = money(row.get("gain"))
        if gain >= 0:
            gains += gain
        else:
            losses += -gain
    return [
        ("13.1", wanted["13.1"], str(len(disposals))),
        ("13.2", wanted["13.2"], pence(proceeds)),
        ("13.3", wanted["13.3"], pence(costs)),
        ("13.4", wanted["13.4"], pence(gains)),
        ("13.5", wanted["13.5"], pence(losses)),
    ]


def _summary_from(disposals: Sequence[Mapping[str, Any]]) -> Dict[str, str]:
    proceeds = sum((money(row.get("proceeds")) for row in disposals), Decimal(0))
    costs = sum((money(row.get("cost")) + money(row.get("fees")) for row in disposals), Decimal(0))
    gain = sum((money(row.get("gain")) for row in disposals), Decimal(0))
    return {
        "disposals": str(len(disposals)),
        "proceeds": pence(proceeds),
        "allowable_costs": pence(costs),
        "total_gain": pence(gain if gain > 0 else Decimal(0)),
        "losses": pence(-gain if gain < 0 else Decimal(0)),
    }


def _income_lines(bundle: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    if bundle.get("mirror"):
        return list(mirror_out.income_lines(bundle["mirror"]))
    report = {"income": {"rows": list(bundle.get("income_rows") or [])}}
    schedule = build_schedule(report, bundle.get("rows") or [], int(bundle.get("year") or 0))
    return list(schedule.get("rows") or [])


def _other_lines(bundle: Mapping[str, Any]) -> List[Dict[str, str]]:
    if bundle.get("mirror"):
        return [dict(row) for row in bundle["mirror"]["other"]]
    capital = Decimal(0)
    futures = futures_report(
        list(bundle.get("rows") or []), capital, False, int(bundle.get("year") or 0)
    )
    lines = []
    for row in futures.get("rows") or []:
        kind = str(row.get("bucket") or "")
        if kind == "capital_other":
            kind = "other property"
        elif kind == "realised":
            kind = "futures"
        lines.append(
            {
                "date": str(row.get("date") or ""),
                "asset": "",
                "kind": kind or "futures",
                "amount": str(row.get("amount") or ""),
            }
        )
    for row in bundle.get("rows") or []:
        if str(row.get("type") or "").startswith("Margin"):
            continue
        if bucket_for(row) not in {"derivatives", "other", "staking"}:
            continue
        if bucket_for(row) == "staking":
            continue
        amount = money(row.get("gain") or row.get("buy_value") or row.get("amount"))
        if str(row.get("type") or "") == "Margin-Loss":
            amount = -abs(amount)
        lines.append(
            {
                "date": _day(row),
                "asset": str(
                    row.get("buy_asset") or row.get("sell_asset") or row.get("asset") or ""
                ),
                "kind": bucket_for(row),
                "amount": pence(amount),
            }
        )
    return lines


def _gift_rows(bundle: Mapping[str, Any]) -> List[List[str]]:
    rows = []
    for row in bundle.get("rows") or []:
        kind = _gift_kind(row)
        if not kind:
            continue
        disposed = "no" if kind in {"lost", "stolen"} else "yes"
        note = _NOT_DISPOSED if disposed == "no" else str(row.get("note") or "")
        value = row.get("buy_value") or row.get("sell_value") or row.get("value") or "0"
        asset = str(row.get("buy_asset") or row.get("sell_asset") or row.get("asset") or "")
        rows.append([_day(row), asset, kind, str(value), disposed, note])
    return rows


def _gift_kind(row: Mapping[str, Any]) -> str:
    text = " ".join(str(row.get(key) or "") for key in ("type", "tag", "note", "kind")).casefold()
    if "stolen" in text:
        return "stolen"
    if "lost" in text:
        return "lost"
    if "donation" in text or "donated" in text:
        return "donation"
    if "gift" in text:
        return "gift"
    if "cashback" in text:
        return "cashback"
    return ""


def _costs(bundle: Mapping[str, Any]) -> Decimal:
    total = Decimal(0)
    for row in bundle.get("disposals") or []:
        total += money(row.get("cost")) + money(row.get("fees"))
    for row in _income_lines(bundle):
        total += money(row.get("expenses") or row.get("fees"))
    futures = futures_report(list(bundle.get("rows") or []), Decimal(0), False)
    total += money(futures.get("trading_fees")) + money(futures.get("funding_fees"))
    return total


_TRANSFER_TYPES = frozenset(
    {"withdrawal", "deposit", "crypto_withdrawal", "crypto_deposit", "transfer"}
)


def _fee_parts(bundle: Mapping[str, Any]) -> Dict[str, Decimal]:
    """Fees split three ways for the costs tile. No disposal cost basis.

    ``disposal_fees`` are fees on disposals. ``transfer_fees`` are network fees on transfer
    rows; each is already in the gains as a small disposal of the fee token and is shown for
    comparison with Koinly only. ``income_futures`` are income expenses plus futures trading
    and funding fees. Trade and sell fees sit in disposal fees, so only transfer rows are read
    from ``rows``.
    """
    disposal_fees = sum(
        (money(row.get("fees")) for row in bundle.get("disposals") or []), Decimal(0)
    )
    income_futures = sum(
        (money(row.get("expenses") or row.get("fees")) for row in _income_lines(bundle)),
        Decimal(0),
    )
    futures = futures_report(list(bundle.get("rows") or []), Decimal(0), False)
    income_futures += money(futures.get("trading_fees")) + money(futures.get("funding_fees"))
    transfer_fees = Decimal(0)
    for row in bundle.get("rows") or []:
        if str(row.get("type") or "").casefold() in _TRANSFER_TYPES:
            transfer_fees += money(row.get("fee_value") or row.get("fees"))
    return {
        "disposal_fees": disposal_fees,
        "transfer_fees": transfer_fees,
        "income_futures": income_futures,
    }


def _fees_only(bundle: Mapping[str, Any]) -> Decimal:
    """The costs tile total: the three fee parts added together, without disposal cost."""
    return sum(_fee_parts(bundle).values(), Decimal(0))


def tile_costs(bundle: Mapping[str, Any]) -> Dict[str, str]:
    """Display figures for the tax year page: the fees total, its three parts and cost basis.

    These figures are for display only; they are not used by exports or the done
    snapshot.
    """
    parts = _fee_parts(bundle)
    disposal_costs = Decimal(0)
    for row in bundle.get("disposals") or []:
        disposal_costs += money(row.get("cost"))
    return {
        "fees": pence(sum(parts.values(), Decimal(0))),
        "disposal_fees": pence(parts["disposal_fees"]),
        "transfer_fees": pence(parts["transfer_fees"]),
        "income_futures": pence(parts["income_futures"]),
        "disposal_costs": pence(disposal_costs),
    }


_GIFT_TILE_TYPES = {
    "gift-sent": "gift",
    "donation": "donation",
    "charity-sent": "donation",
    "lost": "lost",
    "stolen": "stolen",
}


def _gift_tile_kind(row: Mapping[str, Any]) -> str:
    """Gift sent, donation, lost or stolen, for the tile only. Received rows never count."""
    row_type = str(row.get("type") or "").casefold()
    if row_type in _GIFT_TILE_TYPES:
        return _GIFT_TILE_TYPES[row_type]
    if "received" in row_type or row.get("buy_asset") or row.get("buy_value"):
        return ""
    if not (row.get("sell_asset") or row.get("sell_value")):
        return ""
    kind = _gift_kind(row)
    return kind if kind in {"gift", "donation", "lost", "stolen"} else ""


def tile_gifts(bundle: Mapping[str, Any]) -> Dict[str, Any]:
    """Display figures for the gifts tile: outgoing gifts, donations, lost and stolen only.

    Not used by exports or the done snapshot. Gifts received are acquisitions and are left out.
    """
    rows: List[Dict[str, str]] = []
    total = Decimal(0)
    for row in bundle.get("rows") or []:
        kind = _gift_tile_kind(row)
        if not kind:
            continue
        value = money(row.get("sell_value") or row.get("value"))
        total += value
        rows.append(
            {
                "date": _day(row),
                "asset": str(row.get("sell_asset") or row.get("asset") or ""),
                "kind": kind,
                "value": pence(value),
            }
        )
    return {"total": pence(total), "count": len(rows), "rows": rows}


def _pool_side(point: str, as_of: str, assets: Sequence[Mapping[str, Any]]) -> List[List[str]]:
    rows = []
    for asset in assets:
        cost = money(asset.get("cost"))
        fees = money(asset.get("fees"))
        rows.append(
            [
                point,
                as_of,
                str(asset.get("asset") or ""),
                str(asset.get("quantity") or ""),
                pence(cost),
                pence(fees),
                pence(cost + fees),
            ]
        )
    return rows


def _pools_from_rows(bundle: Mapping[str, Any]) -> List[List[str]]:
    start = bundle["start"]
    end = bundle["end"]
    state: Dict[str, Dict[str, Decimal]] = {}
    beginning: Dict[str, Dict[str, Decimal]] = {}
    seen_start = False
    for row in _sorted_rows(bundle.get("all_rows") or []):
        day = _day(row)
        if day and day >= start.isoformat() and not seen_start:
            beginning = _copy_pools(state)
            seen_start = True
        if day and day > end.isoformat():
            break
        _apply_pool(state, row)
    if not seen_start:
        beginning = {}
    ending = _copy_pools(state)
    rows = _pool_side("beginning", start.isoformat(), _pool_assets(beginning))
    rows += _pool_side("end", end.isoformat(), _pool_assets(ending))
    return rows


def _pool_assets(state: Mapping[str, Mapping[str, Decimal]]) -> List[Dict[str, str]]:
    assets = []
    for name in sorted(state):
        quantity = state[name]["quantity"]
        if quantity == 0:
            continue
        assets.append(
            {
                "asset": name,
                "quantity": f"{quantity}",
                "cost": pence(state[name]["cost"]),
                "fees": "0.00",
            }
        )
    return assets


def _apply_pool(state: Dict[str, Dict[str, Decimal]], row: Mapping[str, Any]) -> None:
    if _is_lost(row):
        return
    buy = str(row.get("buy_asset") or "")
    sell = str(row.get("sell_asset") or "")
    if buy:
        slot = state.setdefault(buy, {"quantity": Decimal(0), "cost": Decimal(0)})
        slot["quantity"] += money(row.get("buy_quantity"))
        slot["cost"] += money(row.get("buy_value")) + money(row.get("fee_value"))
    if sell:
        slot = state.setdefault(sell, {"quantity": Decimal(0), "cost": Decimal(0)})
        quantity = money(row.get("sell_quantity"))
        if slot["quantity"] > 0 and quantity > 0:
            removed = slot["cost"] * min(quantity, slot["quantity"]) / slot["quantity"]
            slot["cost"] -= removed
        slot["quantity"] -= quantity
        if slot["quantity"] < 0:
            slot["quantity"] = Decimal(0)
            slot["cost"] = Decimal(0)


def _apply_value(state: Dict[str, Dict[str, Decimal]], row: Mapping[str, Any]) -> None:
    buy = str(row.get("buy_asset") or "")
    sell = str(row.get("sell_asset") or "")
    if buy:
        slot = state.setdefault(buy, {"quantity": Decimal(0), "value": Decimal(0)})
        slot["quantity"] += money(row.get("buy_quantity"))
        slot["value"] += money(row.get("buy_value"))
    if sell:
        slot = state.setdefault(sell, {"quantity": Decimal(0), "value": Decimal(0)})
        slot["quantity"] -= money(row.get("sell_quantity"))
        slot["value"] -= money(row.get("sell_value"))


def _copy_pools(state: Mapping[str, Mapping[str, Decimal]]) -> Dict[str, Dict[str, Decimal]]:
    return {key: dict(value) for key, value in state.items()}


def _save_enquiry(root: Any, year: int, text: str) -> None:
    from .report_io import write_text  # pylint: disable=import-outside-toplevel

    write_text(root / "enquiry-record" / f"{year}-transactions.csv", text)


def _safe_report(desk: Any, year: int) -> Optional[Dict[str, Any]]:
    if not desk.all_rows():
        return None
    try:
        report = desk.report(year)
    except DeskError:
        return None
    if isinstance(report, dict):
        return report
    return None


def _kept(rows: Sequence[Mapping[str, Any]], start: date, end: date) -> List[Mapping[str, Any]]:
    return [row for row in rows if in_span(row.get("date_iso") or row.get("date"), start, end)]


def _lost_disposal(row: Mapping[str, Any]) -> bool:
    text = str(row.get("disposal_type") or "").casefold()
    return "lost" in text or "stolen" in text


def _is_lost(row: Mapping[str, Any]) -> bool:
    return _gift_kind(row) in {"lost", "stolen"}


def _row_in(row: Mapping[str, Any], start: date, end: date) -> bool:
    return in_span(row.get("date") or row.get("timestamp") or row.get("date_iso"), start, end)


def _years_touched(start: date, end: date) -> List[int]:
    year = tax_year_containing(start)
    last = tax_year_containing(end)
    found = []
    while year <= last:
        found.append(year)
        year += 1
    return found


def _month_keys(start: date, end: date) -> List[str]:
    keys = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
        if len(keys) > 36:
            break
    return keys


def _sorted_rows(rows: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return sorted(rows, key=_day)


def _day(row: Mapping[str, Any]) -> str:
    return str(row.get("date") or row.get("timestamp") or row.get("date_iso") or "")[:10]


def _touched(row: Mapping[str, Any]) -> List[str]:
    found = []
    for key in ("buy_asset", "sell_asset", "asset"):
        asset = str(row.get(key) or "")
        if asset and asset not in found:
            found.append(asset)
    return found


def period_bounds(year: int) -> Tuple[date, date]:
    return config.get_tax_year_start(year), config.get_tax_year_end(year)


def sa108_totals(bundle: Mapping[str, Any]) -> List[Tuple[str, str, str]]:
    """SA108 box totals for the capital gains in this bundle."""
    return _sa108_totals(bundle)


def income_lines(bundle: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    """Income lines that feed SA100 TR3."""
    return _income_lines(bundle)


def other_gain_lines(bundle: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Futures and miscellaneous income, kept out of capital gains."""
    return _other_lines(bundle)
