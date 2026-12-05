# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""HTTP routes for the tax report page, the ledgers and the Koinly comparison."""

# pylint: disable=protected-access

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from typing import Any, Dict, List, Tuple
from urllib.parse import parse_qs, urlencode, urlparse

from . import calc_jobs
from .bridge import bridge_model, parse_year
from .errors import DeskError
from .koinly_compare import (
    _blocks,
    accept_difference,
    compare_desk,
    comparison_csv,
    comparison_pdf,
    has_imports,
    load_cached_comparison,
    store_report_files,
)
from .koinly_reconcile import load_tolerance, save_tolerance
from .loss_ledgers import (
    capital_ledger_for,
    claim_whole_pool,
    miscellaneous_for,
    schedule_claims,
)
from .report_files import (
    complete_report,
    formats_for,
    known_slug,
    load_bundle,
    render_download,
    with_mirror,
)
from .report_io import BANNER, pence
from .reports_desk import mark_done, page_model, resolve_period, tax_years

_FILE = re.compile(r"^/reports/files/([a-z-]+)\.(csv|xlsx|pdf)$")
_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def dispatch(handler: Any, desk: Any, method: str, path: str) -> None:
    """Serve one reports route, or a plain 404."""
    if path == "/reports" and method == "GET":
        _page(handler, desk)
        return
    if path == "/reports/complete" and method == "GET":
        _complete_page(handler, desk)
        return
    if path == "/reports/done" and method == "POST":
        _done(handler, desk)
        return
    if path == "/reports/ledgers" and method == "GET":
        _ledgers(handler, desk)
        return
    if path == "/reports/ledgers/negligible" and method == "POST":
        _negligible(handler, desk)
        return
    if path.startswith("/reports/compare") or path == "/reports/bridge":
        if _compare_route(handler, desk, method, path):
            return
    match = _FILE.match(path)
    if match and method == "GET":
        _download(handler, desk, match.group(1), match.group(2))
        return
    handler._plain(404, "That page is not on this desk.")


def _compare_route(handler: Any, desk: Any, method: str, path: str) -> bool:
    if path == "/reports/bridge" and method == "GET":
        _bridge(handler, desk)
    elif path == "/reports/compare" and method == "GET":
        _compare(handler, desk)
    elif path == "/reports/compare" and method == "POST":
        _compare_post(handler, desk)
    elif path == "/reports/compare/accept" and method == "POST":
        _accept(handler, desk)
    elif path == "/reports/compare/tolerance" and method == "POST":
        _tolerance(handler, desk)
    elif path == "/reports/compare.csv" and method == "GET":
        _compare_file(handler, desk, "csv")
    elif path == "/reports/compare.pdf" and method == "GET":
        _compare_file(handler, desk, "pdf")
    else:
        return False
    return True


def _page(handler: Any, desk: Any) -> None:
    period = _period(handler, desk)
    year = int(period["year"])
    kind = f"reports-{period['kind']}-{period['start']}-{period['end']}"

    def render(model: Any) -> None:
        handler._page(
            "reports.html",
            "Tax reports",
            section="reports",
            tax_year=year,
            years=_switcher(model),
            view=model,
        )

    calc_jobs.serve(
        handler,
        desk,
        kind,
        year,
        lambda: page_model(desk, period),
        render,
        title="Tax reports",
        section="reports",
    )


def _complete_page(handler: Any, desk: Any) -> None:
    period = _period(handler, desk)
    year = int(period["year"])
    bundle = with_mirror(load_bundle(desk, period["start"], period["end"], year), desk.root)
    view = complete_report(bundle)
    view["banner"] = BANNER
    view["period"] = {
        "kind": period["kind"],
        "year": year,
        "start": (
            period["start"].isoformat()
            if hasattr(period["start"], "isoformat")
            else str(period["start"])
        ),
        "end": (
            period["end"].isoformat() if hasattr(period["end"], "isoformat") else str(period["end"])
        ),
        "label": period["label"],
    }
    handler._page(
        "complete.html",
        "Complete tax report",
        section="reports",
        tax_year=year,
        view=view,
    )


def _bridge(handler: Any, desk: Any) -> None:
    query = parse_qs(urlparse(handler.path).query)
    wanted = parse_year(_first(query, "year") or _first(query, "tax_year"))
    period = resolve_period(_today(), str(wanted) if wanted else "")
    year = int(period["year"])
    handler._page(
        "bridge.html",
        "Reconcile with Koinly",
        section="reports",
        tax_year=year,
        years=_switcher_years(),
        view=bridge_model(desk, period),
    )


def _done(handler: Any, desk: Any) -> None:
    form = handler._req.form
    period = resolve_period(
        _today(),
        form.get("tax_year", ""),
        form.get("period", ""),
        form.get("start", ""),
        form.get("end", ""),
    )
    model = page_model(desk, period)
    mark_done(desk.root, period, model["figures"], datetime.now())
    handler._redirect(_back(period))


def _ledgers(handler: Any, desk: Any) -> None:
    year = _year(handler)
    handler._page(
        "reports_ledgers.html",
        "Loss ledgers",
        section="reports",
        tax_year=year,
        years=_switcher_years(),
        view={
            "year": year,
            "negligible": schedule_claims(desk.root, year),
            "capital": capital_ledger_for(desk),
            "miscellaneous": miscellaneous_for(desk, year),
        },
    )


def _negligible(handler: Any, desk: Any) -> None:
    form = handler._req.form
    year = form.get("tax_year", "")
    claim_whole_pool(
        desk.root,
        form.get("asset", ""),
        handler._actor(),
        form.get("value", ""),
        form.get("claim_date", ""),
        form.get("pool_cost", ""),
        form.get("pool_quantity", ""),
        form.get("claim_quantity", ""),
        form.get("book_quantity", ""),
    )
    handler._redirect(f"/reports/ledgers?tax_year={year}")


_SHOW_VALUES = ("all", "unmatched", "unexplained")


@dataclass(frozen=True)
class FilteredSection:
    """One comparison report, with counts taken from the unfiltered rows."""

    title: str
    rows: List[Any]
    total: int
    unmatched: int

    @property
    def heading(self) -> str:
        return f"{self.title} ({self.unmatched} unmatched of {self.total})"


def normalise_show(value: Any) -> str:
    """all, unmatched or unexplained; anything else is all."""
    text = str(value or "").strip().casefold()
    return text if text in _SHOW_VALUES else "all"


def filter_sections(board: Any, show: Any) -> List[FilteredSection]:
    """Section tables for the chosen filter. The board itself is left unchanged."""
    if board is None:
        return []
    mode = normalise_show(show)
    found: List[FilteredSection] = []
    for section in board.get("sections") or []:
        rows = list(section.get("rows") or [])
        found.append(
            FilteredSection(
                title=str(section.get("title") or ""),
                rows=[row for row in rows if _keep(row, mode)],
                total=len(rows),
                unmatched=sum(1 for row in rows if row.get("status") != "matched"),
            )
        )
    return found


def compare_url(year: Any, show: Any = "all") -> str:
    params = {"tax_year": str(year)}
    mode = normalise_show(show)
    if mode != "all":
        params["show"] = mode
    return f"/reports/compare?{urlencode(params)}"


def _keep(row: Any, show: str) -> bool:
    if show == "unmatched":
        return row.get("status") != "matched"
    if show == "unexplained":
        return _blocks(row)
    return True


def _show_param(handler: Any) -> str:
    return normalise_show(_first(parse_qs(urlparse(handler.path).query), "show"))


def _compare(handler: Any, desk: Any) -> None:
    year = _year(handler)
    show = _show_param(handler)
    imported = has_imports(desk.root, year)

    def render(board: Any) -> None:
        handler._page(
            "reports_compare.html",
            "Koinly comparison",
            section="reports",
            tax_year=year,
            years=_switcher_years(),
            view=board,
            sections=filter_sections(board, show),
            show=show,
            tolerance=pence(load_tolerance(desk.root)),
            imported=imported,
        )

    if not imported:
        render(None)
        return
    cached = load_cached_comparison(desk, year)
    if cached is not None:
        render(cached)
        return
    calc_jobs.serve(
        handler,
        desk,
        "compare",
        year,
        lambda: compare_desk(desk, year),
        render,
        title="Koinly comparison",
        section="reports",
    )


def _compare_post(handler: Any, desk: Any) -> None:
    fields, files = _uploaded(handler.headers.get("Content-Type", ""), handler._req.raw)
    year = int(resolve_period(_today(), fields.get("tax_year", ""))["year"])
    payloads = {
        key: files.get(key, ("", b""))[1]
        for key in ("capital_gains", "income", "other_gains", "holdings", "hmrc")
    }
    store_report_files(desk.root, year, payloads)
    handler._redirect(f"/reports/compare?tax_year={year}")


def _accept(handler: Any, desk: Any) -> None:
    form = handler._req.form
    year = int(resolve_period(_today(), form.get("tax_year", ""))["year"])
    accept_difference(desk.root, year, form.get("row_id", ""), form.get("note", ""), datetime.now())
    handler._redirect(compare_url(year, form.get("show", "")))


def _tolerance(handler: Any, desk: Any) -> None:
    form = handler._req.form
    year = form.get("tax_year", "")
    save_tolerance(desk.root, form.get("tolerance", ""))
    handler._redirect(compare_url(year, form.get("show", "")))


def _compare_file(handler: Any, desk: Any, fmt: str) -> None:
    year = _year(handler)
    if not has_imports(desk.root, year):
        raise DeskError("Import a Koinly report before exporting the comparison.")
    cached = load_cached_comparison(desk, year)
    if cached is not None:
        _send_comparison(handler, cached, year, fmt)
        return
    if calc_jobs.heavy_ledger(desk.root):

        def render(board: Any) -> None:
            _send_comparison(handler, board, year, fmt)

        calc_jobs.serve(
            handler,
            desk,
            "compare",
            year,
            lambda: compare_desk(desk, year),
            render,
            title="Koinly comparison",
            section="reports",
        )
        return
    _send_comparison(handler, compare_desk(desk, year), year, fmt)


def _send_comparison(handler: Any, board: Any, year: int, fmt: str) -> None:
    if fmt == "pdf":
        body = comparison_pdf(board)
        content = _TYPES["pdf"]
    else:
        body = comparison_csv(board).encode("utf-8")
        content = _TYPES["csv"]
    handler._send(200, body, content, f"koinly-comparison-{year}.{fmt}")


def _download(handler: Any, desk: Any, slug: str, fmt: str) -> None:
    if not known_slug(slug) or fmt not in formats_for(slug):
        handler._plain(404, "That report is not on this desk.")
        return
    period = _period(handler, desk)
    bundle = load_bundle(desk, period["start"], period["end"], int(period["year"]))
    body = render_download(slug, fmt, with_mirror(bundle, desk.root), desk.root)
    handler._send(200, body, _TYPES[fmt], f"{slug}-{period['year']}.{fmt}")


def _period(handler: Any, desk: Any) -> Any:
    del desk
    query = parse_qs(urlparse(handler.path).query)
    form = getattr(handler._req, "form", {})
    source = form if form.get("tax_year") or form.get("period") else {}
    return resolve_period(
        _today(),
        _first(query, "tax_year") or source.get("tax_year", ""),
        _first(query, "period") or source.get("period", ""),
        _first(query, "start") or source.get("start", ""),
        _first(query, "end") or source.get("end", ""),
    )


def _year(handler: Any) -> int:
    query = parse_qs(urlparse(handler.path).query)
    text = _first(query, "tax_year")
    period = resolve_period(_today(), text)
    return int(period["year"])


def _back(period: Any) -> str:
    if period["kind"] == "custom":
        start = period["start"].isoformat()
        end = period["end"].isoformat()
        return f"/reports?period=custom&start={start}&end={end}"
    return f"/reports?tax_year={period['year']}"


def _switcher(model: Any) -> Any:
    return [{"year": item["year"], "label": item["option"]} for item in model["years"]]


def _switcher_years() -> Any:
    return [{"year": item["year"], "label": item["option"]} for item in tax_years(_today())]


def _today() -> date:
    return date.today()


def _uploaded(
    content_type: str, body: bytes
) -> Tuple[Dict[str, str], Dict[str, Tuple[str, bytes]]]:
    if "multipart/form-data" not in content_type:
        raise DeskError("The import form was not sent as a file upload.")
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    message = BytesParser(policy=policy.default).parsebytes(header + body)
    fields: Dict[str, str] = {}
    files: Dict[str, Tuple[str, bytes]] = {}
    if not message.is_multipart():
        raise DeskError("The import form was empty.")
    for part in message.iter_parts():
        disposition = part.get("Content-Disposition", "")
        if "form-data" not in disposition:
            continue
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str):
            continue
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes):
            data = b""
        uploaded = part.get_filename()
        if uploaded:
            files[name] = (uploaded, data)
        else:
            fields[name] = data.decode("utf-8", errors="replace")
    return fields, files


def _first(query: Any, key: str) -> str:
    values = query.get(key) or []
    return values[0].strip() if values else ""
