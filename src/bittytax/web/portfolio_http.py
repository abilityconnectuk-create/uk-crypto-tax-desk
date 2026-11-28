# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Routes for the portfolio page extras: prices, harvesting, NFTs and the enquiry bundle."""

# pylint: disable=protected-access

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urlparse

from .enquiry_bundle import RETENTION, build_bundle, bundle_path, list_bundles, verify
from .errors import DeskError
from .harvest import harvest_view
from .nfts import nft_view
from .position_book import as_date, list_assets
from .spot_prices import refresh_current
from .taxyear import tax_year_containing


def dispatch(handler: Any, desk: Any, method: str, path: str) -> bool:
    """Serve a portfolio route. Returns False when the path belongs elsewhere."""
    if path == "/prices/current" and method == "POST":
        _refresh(handler, desk)
    elif path == "/harvest" and method == "GET":
        _harvest(handler, desk)
    elif path == "/nfts" and method == "GET":
        _nfts(handler, desk)
    elif path == "/enquiry" and method == "GET":
        _enquiry(handler, desk, None)
    elif path == "/enquiry/build" and method == "POST":
        _build(handler, desk)
    elif path == "/enquiry/verify" and method == "POST":
        _verify(handler, desk)
    elif path == "/enquiry/download" and method == "GET":
        _download(handler, desk)
    else:
        return False
    return True


def _refresh(handler: Any, desk: Any) -> None:
    form = handler._req.form
    refresh_current(desk.root, list_assets(desk.all_rows()), date.today())
    handler._redirect(_safe_next(form.get("next", "/")))


def _harvest(handler: Any, desk: Any) -> None:
    query = _query(handler)
    amounts = {}
    for key, values in query.items():
        if key.startswith("amount_") and values:
            amounts[key[len("amount_") :]] = values[0]
    view = harvest_view(desk, date.today(), amounts, as_date(_first(query, "on")))
    handler._page(
        "harvest.html",
        "Loss harvesting",
        section="harvest",
        view=view,
        tax_year=view["tax_year"],
    )


def _nfts(handler: Any, desk: Any) -> None:
    handler._page(
        "nfts.html",
        "NFTs",
        section="nfts",
        view=nft_view(desk),
        tax_year=tax_year_containing(date.today()),
    )


def _enquiry(handler: Any, desk: Any, result: Optional[Dict[str, Any]]) -> None:
    year = _year(handler, True)
    query = _query(handler)
    handler._page(
        "enquiry.html",
        "Enquiry bundle",
        section="enquiry",
        tax_year=year,
        view={
            "year": year,
            "bundles": list_bundles(desk.root, year),
            "retention": RETENTION,
            "result": result,
            "built": _first(query, "built"),
            "banner": "AWAITING TAX REVIEW",
        },
    )


def _build(handler: Any, desk: Any) -> None:
    year = _posted_year(handler)
    built = build_bundle(desk, year, who=handler._actor())
    handler._redirect(f"/enquiry?tax_year={year}&built={quote(built['name'])}")


def _verify(handler: Any, desk: Any) -> None:
    form = handler._req.form
    year = _posted_year(handler)
    try:
        result = verify(bundle_path(desk.root, year, form.get("name", "")))
    except DeskError as exc:
        result = {
            "ok": False,
            "zip_ok": False,
            "files": [],
            "error": str(exc),
            "retention": RETENTION,
        }
    handler._page(
        "enquiry.html",
        "Enquiry bundle",
        section="enquiry",
        tax_year=year,
        view={
            "year": year,
            "bundles": list_bundles(desk.root, year),
            "retention": RETENTION,
            "result": result,
            "built": "",
            "banner": "AWAITING TAX REVIEW",
        },
    )


def _download(handler: Any, desk: Any) -> None:
    query = _query(handler)
    year = _year(handler, True)
    path = bundle_path(desk.root, year, _first(query, "name"))
    handler._send(200, path.read_bytes(), "application/zip", path.name)


def _posted_year(handler: Any) -> int:
    raw = handler._req.form.get("tax_year", "")
    if str(raw).isdigit():
        return int(raw)
    return tax_year_containing(date.today())


def _year(handler: Any, from_query: bool) -> int:
    raw = _first(_query(handler), "tax_year") if from_query else ""
    if str(raw).isdigit():
        return int(raw)
    return tax_year_containing(date.today())


def _query(handler: Any) -> Dict[str, List[str]]:
    return parse_qs(urlparse(handler.path).query)


def _first(query: Dict[str, List[str]], key: str) -> str:
    values = query.get(key) or []
    return str(values[0]) if values else ""


def _safe_next(value: str) -> str:
    text = (value or "/").strip()
    if not text.startswith("/") or text.startswith("//") or "\\" in text:
        return "/"
    parsed = urlparse(text)
    if parsed.scheme or parsed.netloc:
        return "/"
    return text
