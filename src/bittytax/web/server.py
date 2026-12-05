# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""HTTP server for the desk. This computer is open. Any other host must sign in."""

from __future__ import annotations

import json
import mimetypes
import re
import subprocess
from datetime import date
from decimal import Decimal, InvalidOperation
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse

import jinja2

from ..report import ReportLog
from . import DEFAULT_TAX_YEAR, calc_jobs
from .accountant_pack import build_zip
from .allocation_desk import claim_codes, link_manually, mark_negligible
from .auth import (
    DeskAuth,
    Session,
    canonical_bind_host,
    cookie_is_secure,
    host_allowed,
    hostname_of,
    is_direct_loopback,
    is_tailscale_ip,
    safe_next,
)
from .backup import (
    backup_now,
    ensure_daily_backup,
    list_backups,
    restore_backup,
    retention_count,
    save_retention,
)
from .box_inputs import save_rtt
from .config_view import config_snapshot
from .convert import allowed_types
from .cost_basis import trace_rows
from .dashboard import tax_year_containing
from .defi_apply import pending_preview
from .desk_settings import load_settings, page_model
from .engine_run import supported_years
from .errors import DeskError
from .events import append_event
from .exchange_csv import accept_row, held_upload
from .exchange_csv import review_items as exchange_review
from .exchange_csv import show_comparison, staged_location
from .filing import save_threshold
from .futures import save_toggle
from .glossary import GLOSSARY
from .identity import LOOPBACK, actor_for, trusted_tailscale_user
from .import_inspect import find_problem, load_problems
from .koinly_check import store_uploads
from .koinly_mirror import basis_name
from .koinly_reconcile import save_tolerance
from .koinly_reports import mirror_data, switch_report, switch_sa108
from .losses import for_year, save_claim, save_opening, schedule
from .matching import apply_auto_matches, decide, match_view, save_settings
from .nav import HIDEABLE
from .nav import groups as nav_groups
from .pack import pack_context, pack_lines, render_pdf
from .planning import hypothetical, plan_view
from .portfolio_http import dispatch as portfolio_dispatch
from .present import avatar_slot, guided_steps, import_summary, initials, year_title
from .prices import load_misses, missing_slots, price_transactions
from .queues import save_gap, save_transfer_note
from .reports_http import dispatch as reports_dispatch
from .rule_versions import record
from .rules import accountant_review_items, list_rule_years
from .sa108 import sa108_view
from .settings_http import save_desk
from .sources import detect_upload, parser_catalogue
from .sources_extra import (
    extra_status,
    import_coinbase,
    import_evm,
    import_kucoin,
    import_revolut_csv,
    import_solana,
)
from .spam_filter import drop_rows, restore_row
from .store import Desk
from .sync import import_ethereum, import_kraken, secrets_present
from .tax_views import (
    allocation_page,
    futures_page,
    income_page,
    koinly_page,
    match_lines,
    missing_page,
    queue_page,
    spam_page,
    valuation_rows,
)
from .tx_http import (
    add,
    bulk,
    config_lists,
    export_file,
    import_apply,
    import_preview,
)
from .tx_http import save_settings as save_tx_settings
from .tx_http import save_transaction, show_transaction, show_transactions, tag_years
from .updater import describe, repo_root, update_checkout
from .user_rules import (
    apply_enabled_rules,
    load_rules,
    preview_rule,
    save_rule,
    set_enabled,
)
from .wallet_http import accept_posted
from .wallet_http import handle as wallets_handle
from .wallets_desk import review_items as wallet_review
from .when import ago
from .year_end import dismiss_year_end

_STATIC = Path(__file__).resolve().parent / "static"
_ROW_PATH = re.compile(r"^/transactions/([0-9A-Za-zT-]+)/([0-9]+)$")
_PROBLEM_PATH = re.compile(r"^/import/problems/([0-9a-f]+)$")
_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(Path(__file__).resolve().parent / "templates"),
    autoescape=jinja2.select_autoescape(["html"]),
)


def _gbp(value: object) -> str:
    """Format a calculator amount the way the terminal report does."""
    if value is None or value == "":
        return ""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return str(value)
    return ReportLog.format_value(amount)


_ENV.filters["gbp"] = _gbp
_ENV.filters["ago"] = ago
_ENV.filters["slot"] = avatar_slot
_ENV.globals["glossary"] = GLOSSARY
_MAX_BODY = 64 * 1024 * 1024


def serve(root: Path, port: int, host: str = "127.0.0.1") -> None:
    """Serve ``root`` until the process is stopped."""
    httpd = bind_server(root, port, host)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


class _QuietServer(ThreadingHTTPServer):
    """A client that closes the connection is not a server fault."""

    def handle_error(self, request: Any, client_address: Any) -> None:
        if calc_jobs.disconnected():
            return
        super().handle_error(request, client_address)


def bind_server(root: Path, port: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """Bind the desk. The host must be this computer, or a Tailscale address."""
    bind_host = canonical_bind_host(host)
    desk = Desk(root)
    ensure_daily_backup(root)
    desk_auth = DeskAuth(root)
    handler = _handler_for(desk, desk_auth, bind_host)
    ThreadingHTTPServer.allow_reuse_address = True
    return _QuietServer((bind_host, port), handler)


class _Request:  # pylint: disable=too-few-public-methods
    """One HTTP request after the host and session checks."""

    def __init__(self, client: str) -> None:
        self.client = client
        self.cookie_out = ""
        self.raw = b""
        self.form: Dict[str, str] = {}
        self.session = Session(user="", csrf="", exp=0)
        self.direct = False
        self.host_name = ""


def _handler_for(  # pylint: disable=too-many-statements
    desk: Desk, desk_auth: DeskAuth, bind_host: str
) -> type:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        _req: _Request

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            del format, args

        def _dispatch(self, method: str) -> None:
            self._req = _Request(self.client_address[0])
            try:
                if method == "POST":
                    self._req.raw = self._body()
                if not self._admit(method):
                    return
                self._route(method)
            except DeskError as exc:
                self._error_page(str(exc))
            except Exception as exc:  # pylint: disable=broad-exception-caught
                self._plain(500, f"Something went wrong: {exc}")

        def _admit(self, method: str) -> bool:
            decision = self._decision(method)
            if decision is None:
                return True
            status, message = decision
            if status == 303:
                self._redirect(message)
            else:
                self._plain(status, message)
            return False

        def _decision(self, method: str) -> Optional[Tuple[int, str]]:
            host_header = self.headers.get("Host", "") or ""
            self._req.host_name = hostname_of(host_header)
            if not host_allowed(host_header, bind_host):
                return 400, "This desk does not accept that host name."
            if self._req.client not in LOOPBACK and not is_tailscale_ip(self._req.client):
                return 403, "This desk accepts this computer or a Tailscale address only."
            self._open_session()
            if method == "POST":
                self._req.form = _form(self.headers.get("Content-Type", ""), self._req.raw)
                token = self._req.form.get("csrf", "")
                if not desk_auth.csrf_ok(self._req.session, token):
                    return 403, "The form token did not match. Reload the page and try again."
            if self._req.direct:
                return None
            return self._remote_decision(method)

        def _remote_decision(self, method: str) -> Optional[Tuple[int, str]]:
            path = urlparse(self.path).path
            if not desk_auth.password_is_set():
                return (
                    403,
                    "Set a password with bittytax_web --set-password "
                    "before opening this desk from another device.",
                )
            if method == "GET" and path.startswith("/static/"):
                return None
            if path == "/login":
                return None
            if self._req.session.user:
                return None
            if method == "GET":
                target = self.path
                if not target.startswith("/") or target.startswith("//"):
                    target = "/"
                return 303, "/login?next=" + quote(target, safe="/?=&")
            return 403, "Sign in before sending that form."

        def _open_session(self) -> None:
            self._req.direct = is_direct_loopback(self._req.host_name, self._req.client)
            found = desk_auth.open_session(self.headers.get("Cookie", "") or "")
            self._remember(found if found is not None else desk_auth.new_session())

        def _remember(self, session: Session) -> None:
            self._req.session = session
            if not session.fresh:
                return
            secure = cookie_is_secure(self._req.host_name, self._req.client, self.headers)
            self._req.cookie_out = desk_auth.cookie(session, secure=secure)

        def _route(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            if self._special(method, path):
                return
            row = _ROW_PATH.match(path)
            if row and method == "GET":
                show_transaction(self, desk, f"{row.group(1)}:{row.group(2)}", "")
                return
            if row and method == "POST":
                save_transaction(self, desk, f"{row.group(1)}:{row.group(2)}")
                return
            routes = {
                ("GET", "/"): self._home,
                ("POST", "/year-end/dismiss"): self._year_end_dismiss,
                ("GET", "/update"): lambda: self._update("", ""),
                ("POST", "/update"): self._update_post,
                ("GET", "/import"): self._import_form,
                ("GET", "/import/add"): self._import_add,
                ("GET", "/import/problems"): self._import_problems,
                ("POST", "/import/detect"): self._import_detect,
                ("POST", "/import"): self._import_post,
                ("POST", "/import/exchange"): self._exchange_post,
                ("GET", "/exchanges"): lambda: self._exchanges(query),
                ("POST", "/review/exchange"): self._exchange_accept,
                ("GET", "/transactions"): lambda: show_transactions(self, desk, query),
                ("POST", "/transactions/bulk"): lambda: bulk(self, desk),
                ("POST", "/transactions/add"): lambda: add(self, desk),
                ("GET", "/transactions/export.csv"): lambda: export_file(self, desk, query, "csv"),
                ("POST", "/transactions/export.csv"): lambda: export_file(self, desk, query, "csv"),
                ("GET", "/transactions/export.xlsx"): lambda: export_file(
                    self, desk, query, "xlsx"
                ),
                ("POST", "/transactions/export.xlsx"): lambda: export_file(
                    self, desk, query, "xlsx"
                ),
                ("POST", "/transactions/import-preview"): lambda: import_preview(
                    self,
                    desk,
                    *_uploaded_file(self.headers.get("Content-Type", ""), self._req.raw),
                ),
                ("POST", "/transactions/import-apply"): lambda: import_apply(self, desk),
                ("GET", "/settings"): lambda: self._redirect("/config"),
                ("POST", "/settings/save"): lambda: save_desk(self, desk),
                ("POST", "/settings/lists"): lambda: save_tx_settings(
                    self, desk, _listed_file(self)
                ),
                ("GET", "/rules"): lambda: self._rules(query),
                ("POST", "/rules"): self._rules_add,
                ("POST", "/rules/apply"): self._rules_apply,
                ("POST", "/rules/toggle"): self._rules_toggle,
                ("GET", "/review"): lambda: self._review(query),
                ("GET", "/health"): lambda: self._health(query),
                ("GET", "/report"): lambda: self._report(query),
                ("GET", "/report/pack"): lambda: self._pack(query, pdf=False),
                ("GET", "/report/pack.pdf"): lambda: self._pack(query, pdf=True),
                ("GET", "/report/accountant.zip"): lambda: self._accountant(query),
                ("GET", "/report.csv"): lambda: self._report_csv(query),
                ("GET", "/koinly"): lambda: self._koinly(query),
                ("POST", "/koinly"): self._koinly_post,
                ("POST", "/koinly/tolerance"): self._koinly_tolerance,
                ("GET", "/income"): lambda: self._income(query),
                ("GET", "/futures"): lambda: self._futures(query),
                ("POST", "/futures"): self._futures_save,
                ("GET", "/missing-cost"): lambda: self._missing(query),
                ("GET", "/spam"): self._spam,
                ("POST", "/spam"): self._spam_post,
                ("GET", "/queues"): lambda: self._queues(query),
                ("POST", "/queues"): self._queues_post,
                ("GET", "/allocations"): self._allocations,
                ("POST", "/allocations"): self._allocations_post,
                ("GET", "/prices"): self._prices,
                ("POST", "/prices/fetch"): self._prices_fetch,
                ("GET", "/plan"): lambda: self._plan("", None, {}),
                ("POST", "/plan"): self._plan_post,
                ("GET", "/ready"): lambda: self._ready(query),
                ("GET", "/ready/print"): lambda: self._ready_print(query),
                ("GET", "/ready.csv"): lambda: self._ready_csv(query),
                ("POST", "/ready/threshold"): self._ready_threshold,
                ("GET", "/matches"): self._matches,
                ("GET", "/cost"): self._cost,
                ("GET", "/defi"): lambda: self._defi(query),
                ("GET", "/losses"): lambda: self._losses(query),
                ("POST", "/losses"): self._losses_save,
                ("GET", "/audit"): self._audit,
                ("POST", "/audit/undo"): self._audit_undo,
                ("POST", "/audit/backup"): self._audit_backup,
                ("POST", "/audit/restore"): self._audit_restore,
                ("POST", "/audit/retention"): self._audit_retention,
                ("POST", "/matches/run"): self._matches_run,
                ("POST", "/matches/decide"): self._matches_decide,
                ("POST", "/matches/settings"): self._matches_settings,
                ("GET", "/sync"): self._sync,
                ("POST", "/sync/ethereum"): self._sync_ethereum,
                ("POST", "/sync/kraken"): self._sync_kraken,
                ("POST", "/sync/evm"): self._sync_evm,
                ("POST", "/sync/solana"): self._sync_solana,
                ("POST", "/sync/kucoin"): self._sync_kucoin,
                ("POST", "/sync/coinbase"): self._sync_coinbase,
                ("POST", "/sync/revolut"): self._sync_revolut,
                ("GET", "/config"): self._config,
                ("GET", "/about"): self._about,
            }
            handler = routes.get((method, path))
            if handler is None:
                self._plain(404, "That page is not on this desk.")
                return
            handler()

        def _special(self, method: str, path: str) -> bool:
            problem = _PROBLEM_PATH.match(path)
            if path.startswith("/static/"):
                self._static(path)
            elif path == "/login" and method == "GET":
                self._login_get()
            elif path == "/login" and method == "POST":
                self._login_post()
            elif path == "/logout" and method == "POST":
                self._logout()
            elif path == "/review/wallet" and method == "POST":
                accept_posted(self, desk)
            elif path.startswith("/wallets"):
                wallets_handle(self, desk, method, path)
            elif path == "/reports" or path.startswith("/reports/"):
                reports_dispatch(self, desk, method, path)
            elif portfolio_dispatch(self, desk, method, path):
                return True
            elif problem and method == "GET":
                self._import_problem(problem.group(1))
            else:
                return False
            return True

        def _home(self) -> None:
            query = parse_qs(urlparse(self.path).query)
            raw_year = _field(query, "tax_year")
            calc_jobs.serve_home(
                self,
                desk,
                _year(raw_year) if raw_year else 0,
                _field(query, "range") or "all",
                _field(query, "hq"),
                _field(query, "hsort") or "value",
                _field(query, "hdir") or "desc",
                _field(query, "as_at"),
                self.path,
            )

        def _update(self, error: str, message: str) -> None:
            self._page(
                "update.html",
                "Update",
                section="update",
                view=describe(repo_root(), subprocess.run),
                error=error,
                message=message,
            )

        def _update_post(self) -> None:
            root = repo_root()
            if root is None:
                self._update("This checkout is not a git repository.", "")
                return
            try:
                message = update_checkout(root, subprocess.run)
            except DeskError as exc:
                self._update(str(exc), "")
                return
            self._update("", message)

        def _year_end_dismiss(self) -> None:
            dismiss_year_end(desk.root, date.today())
            self._redirect("/")

        def _import_form(self, error: str = "") -> None:
            query = parse_qs(urlparse(self.path).query)
            chosen = _field(query, "imported")
            summary = None
            wallets = []
            for item in desk.imports():
                packed = dict(item)
                packed["ago"] = ago(str(item.get("imported_at") or ""))
                packed["slot"] = avatar_slot(str(item.get("format") or item.get("filename") or "?"))
                wallets.append(packed)
                if item["id"] == chosen:
                    summary = import_summary(item)
                    if _field(query, "again") == "1":
                        summary["idempotent"] = True
            self._page(
                "import.html",
                "Wallets",
                section="import",
                summary=summary,
                wallets=wallets,
                error=error,
                problems=load_problems(desk.root),
            )

        def _import_problems(self) -> None:
            self._page(
                "import_problems.html",
                "Parser problems",
                section="import",
                problems=load_problems(desk.root),
            )

        def _import_problem(self, problem_id: str) -> None:
            self._page(
                "import_problem.html",
                "Parser problem",
                section="import",
                problem=find_problem(desk.root, problem_id),
            )

        def _import_add(self) -> None:
            self._page(
                "import_add.html",
                "Add your data",
                section="import-add",
                parsers=parser_catalogue(),
                error="",
            )

        def _import_detect(self) -> None:
            filename, payload = _uploaded_file(self.headers.get("Content-Type", ""), self._req.raw)
            found = held_upload(filename, payload) or detect_upload(filename, payload)
            self._send(200, json.dumps(found).encode("utf-8"), "application/json")

        def _import_post(self) -> None:
            filename, payload = _uploaded_file(self.headers.get("Content-Type", ""), self._req.raw)
            location, _error = staged_location(desk, filename, payload, self._actor())
            if location:
                self._redirect(location)
                return
            actor = self._actor()
            try:
                entry = desk.import_known(filename, payload, actor)
            except DeskError as exc:
                if exc.problem_id:
                    self._redirect(f"/import/problems/{quote(exc.problem_id)}")
                    return
                raise
            again = "&again=1" if entry.get("idempotent") else ""
            self._redirect(f"/import?imported={quote(entry['id'])}{again}")

        def _rules(self, query: Mapping[str, List[str]]) -> None:
            rules = load_rules(desk.root)
            chosen = _field(query, "preview")
            preview: List[Dict[str, str]] = []
            rule = next((item for item in rules if item.get("id") == chosen), None)
            if rule is not None:
                preview = preview_rule(desk.all_rows(), rule)
            self._page(
                "rules.html",
                "Rules",
                section="rules",
                rules=rules,
                preview=preview,
                preview_id=chosen,
                kinds=allowed_types(),
            )

        def _rules_add(self) -> None:
            rule = save_rule(desk.root, self._req.form)
            append_event(
                desk.root,
                "rule-add",
                self._actor(),
                "Added a labelling rule.",
                {"rule_id": str(rule["id"]), "field": str(rule["field"])},
            )
            self._redirect(f"/rules?preview={quote(str(rule['id']))}")

        def _rules_apply(self) -> None:
            rule_id = self._req.form.get("rule_id", "")
            set_enabled(desk.root, rule_id, True)
            apply_enabled_rules(desk, self._actor())
            self._redirect("/rules")

        def _rules_toggle(self) -> None:
            rule_id = self._req.form.get("rule_id", "")
            enabled = self._req.form.get("enabled", "") == "yes"
            set_enabled(desk.root, rule_id, enabled)
            self._redirect("/rules")

        def _login_get(self) -> None:
            if self._req.session.user:
                nxt = _field(parse_qs(urlparse(self.path).query), "next")
                self._redirect(safe_next(nxt or "/"))
                return
            self._login_form("")

        def _login_post(self) -> None:
            if not desk_auth.password_is_set():
                self._plain(
                    403, "Set a password with bittytax_web --set-password before signing in."
                )
                return
            if desk_auth.limiter.blocked(self._req.client):
                self._plain(429, "Too many sign-in attempts. Wait and try again.")
                return
            if not desk_auth.check_password(self._req.form.get("password", "")):
                desk_auth.limiter.fail(self._req.client)
                if desk_auth.limiter.blocked(self._req.client):
                    self._plain(429, "Too many sign-in attempts. Wait and try again.")
                    return
                self._login_form("That password did not match.")
                return
            desk_auth.limiter.clear(self._req.client)
            header_user = trusted_tailscale_user(
                self.headers, self._req.client, self._req.host_name
            )
            user = header_user or desk_auth.stored_user() or "desk"
            self._remember(desk_auth.new_session(user))
            self._redirect(safe_next(self._req.form.get("next", "/")))

        def _login_form(self, error: str) -> None:
            nxt = self._req.form.get("next") or _field(parse_qs(urlparse(self.path).query), "next")
            self._page(
                "login.html", "Sign in", section="login", error=error, next=safe_next(nxt or "/")
            )

        def _logout(self) -> None:
            self._remember(desk_auth.new_session())
            self._redirect("/")

        def _health(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))

            def render(found: Any) -> None:
                self._page(
                    "health.html",
                    "Health",
                    section="health",
                    health=found,
                    years=supported_years(),
                    tax_year=year,
                    accountant_review=accountant_review_items(year),
                )

            calc_jobs.serve(
                self,
                desk,
                "health",
                year,
                lambda: desk.health(year),
                render,
                title="Data health",
                section="health",
            )

        def _review(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            review = desk.review(year)
            review["queue"] = (
                exchange_review(desk, year)
                + wallet_review(desk, year)
                + list(review.get("queue") or [])
            )
            self._page(
                "review.html",
                "Review",
                section="review",
                review=review,
                types=allowed_types(),
                years=supported_years(),
                tax_year=year,
            )

        def _exchanges(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            show_comparison(
                self, desk, year, _field(query, "exchange"), _field(query, "again") == "1"
            )

        def _exchange_post(self) -> None:
            filename, payload = _uploaded_file(self.headers.get("Content-Type", ""), self._req.raw)
            location, error = staged_location(desk, filename, payload, self._actor())
            if error:
                self._import_form(error)
                return
            self._redirect(location)

        def _exchange_accept(self) -> None:
            form = self._req.form
            year = _year(_form_value(form, "tax_year"))
            accept_row(desk, _form_value(form, "row_id"), self._actor(), form)
            self._redirect(f"/review?tax_year={year}")

        def _report(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            if calc_jobs.defer_report(self, desk, year):
                return
            report = None
            error = ""
            if desk.all_rows() or _field(query, "run") == "1":
                try:
                    report = desk.report(year)
                except DeskError as exc:
                    error = str(exc)
            label = next(
                (item["label"] for item in supported_years() if item["year"] == year),
                str(year),
            )
            health_total = desk.health_count(year) if report else 0
            ready = bool(report and report.get("integrity_ok") and health_total == 0)
            sa108 = (
                sa108_view(
                    report,
                    year,
                    for_year(desk, year),
                    rows=desk.all_rows(),
                    claim_codes=claim_codes(desk.root),
                    root=desk.root,
                )
                if report
                else None
            )
            mirror = mirror_data(desk.root, year) if report else None
            if report and mirror is not None:
                report = switch_report(report, mirror)
                switch_sa108(sa108, mirror)
            self._page(
                "report.html",
                "Tax reports",
                section="report",
                report=report,
                sa108=sa108,
                years=supported_years(),
                tax_year=year,
                year_label=label,
                year_heading=year_title(label),
                deadline=f"31 January {year + 1}",
                ready=ready,
                steps=guided_steps(desk.counts(), health_total),
                records_path=str(desk.records_path),
                error=error,
            )

        def _accountant(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            body = build_zip(desk, year)
            self._send(200, body, "application/zip", f"accountant-{year}.zip")

        def _pack(self, query: Mapping[str, List[str]], pdf: bool) -> None:
            year = _year(_field(query, "tax_year"))
            if not pdf:
                calc_jobs.serve(
                    self,
                    desk,
                    "pack",
                    year,
                    lambda: pack_context(desk, year),
                    lambda found: self._page("pack.html", "Report pack", section="report", **found),
                    title="Report pack",
                    section="report",
                )
                return
            context = pack_context(desk, year)
            body = render_pdf(pack_lines(context))
            if body is not None:
                self._send(200, body, "application/pdf", f"bittytax-{year}-pack.pdf")
                return
            self._page("pack.html", "Report pack", section="report", **context)

        def _koinly(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            calc_jobs.serve(
                self,
                desk,
                "koinly",
                year,
                lambda: koinly_page(desk, year),
                lambda found: self._page(
                    "koinly.html",
                    "Koinly",
                    section="koinly",
                    years=supported_years(),
                    tax_year=year,
                    **found,
                ),
                title="Koinly check",
                section="koinly",
            )

        def _koinly_post(self) -> None:
            fields, files = _parts(self.headers.get("Content-Type", ""), self._req.raw)
            year = _year(fields.get("tax_year", ""))
            summary = files.get("summary", ("", b""))[1]
            complete = files.get("complete", ("", b""))[1]
            if not summary and not complete:
                raise DeskError("Choose a Koinly summary or a complete tax report.")
            store_uploads(desk.root, year, summary, complete)
            record(desk.root, self._actor(), "Imported a Koinly file for comparison.", "override")
            self._redirect(f"/koinly?tax_year={year}")

        def _koinly_tolerance(self) -> None:
            year = _year(self._req.form.get("tax_year", ""))
            save_tolerance(desk.root, self._req.form.get("tolerance", ""))
            record(
                desk.root, self._actor(), "Saved the Koinly reconciliation tolerance.", "override"
            )
            self._redirect(f"/koinly?tax_year={year}")

        def _income(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            self._page(
                "income.html",
                "Income",
                section="income",
                tax_year=year,
                view=income_page(desk, year),
            )

        def _futures(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            self._page(
                "futures.html",
                "Futures",
                section="futures",
                tax_year=year,
                view=futures_page(desk, year),
            )

        def _futures_save(self) -> None:
            year = _year(self._req.form.get("tax_year", ""))
            enabled = self._req.form.get("treat_as_capital") == "yes"
            save_toggle(desk.root, enabled)
            record(
                desk.root,
                self._actor(),
                "Saved the futures comparison switch.",
                "override",
            )
            self._redirect(f"/futures?tax_year={year}")

        def _missing(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            self._page(
                "missing_cost.html",
                "Missing cost",
                section="missing-cost",
                tax_year=year,
                view=missing_page(desk, year),
            )

        def _spam(self) -> None:
            self._page("spam.html", "Spam filter", section="spam", view=spam_page(desk))

        def _spam_post(self) -> None:
            form = self._req.form
            who = self._actor()
            if form.get("action") == "restore":
                restore_row(desk, form.get("row_id", ""), who)
                record(desk.root, who, "Restored a row the spam filter had dropped.", "override")
            else:
                drop_rows(desk, [form.get("row_id", "")], who)
                record(desk.root, who, "Dropped a look-alike row.", "override")
            self._redirect("/spam")

        def _queues(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            self._page(
                "queues.html",
                "Queues",
                section="queues",
                tax_year=year,
                view=queue_page(desk, year),
            )

        def _queues_post(self) -> None:
            form = self._req.form
            who = self._actor()
            if form.get("kind") == "gap":
                save_gap(
                    desk.root,
                    form.get("venue", ""),
                    form.get("status", ""),
                    form.get("note", ""),
                    who,
                )
                record(desk.root, who, "Added a known gap.", "override")
            else:
                save_transfer_note(
                    desk.root, form.get("id", ""), form.get("status", ""), form.get("note", "")
                )
                record(desk.root, who, "Updated an unmatched transfer.", "override")
            self._redirect("/queues")

        def _allocations(self) -> None:
            self._page(
                "allocations.html",
                "Allocations",
                section="allocations",
                view=allocation_page(desk),
            )

        def _allocations_post(self) -> None:
            form = self._req.form
            who = self._actor()
            if form.get("action") == "negligible":
                mark_negligible(
                    desk.root,
                    form.get("asset") or form.get("payment", ""),
                    who,
                    value=form.get("value", "0"),
                    on_date=form.get("on_date", ""),
                    pool_cost=form.get("pool_cost", "0"),
                    earlier_date=form.get("earlier_date", ""),
                    lost_key=form.get("lost_key") == "yes",
                )
                record(
                    desk.root,
                    who,
                    "Recorded a negligible-value claim for the whole pool.",
                    "override",
                )
            else:
                link_manually(desk.root, form.get("payment", ""), form.get("claim", ""), who)
                record(desk.root, who, "Linked an allocation lot by hand.", "override")
            self._redirect("/allocations")

        def _prices(self) -> None:
            rows = desk.all_rows()
            self._page(
                "prices.html",
                "Prices",
                section="prices",
                missing=missing_slots(rows),
                missed=load_misses(desk),
                valuation=valuation_rows(desk)["rows"],
            )

        def _prices_fetch(self) -> None:
            price_transactions(desk)
            self._redirect("/prices")

        def _plan(
            self, error: str, result: Optional[Dict[str, str]], form: Mapping[str, str]
        ) -> None:
            view = plan_view(desk)
            view["result"] = result
            blank = {"asset": "", "quantity": "", "day": "", "proceeds": ""}
            blank.update(form)
            self._page("plan.html", "Planning", section="plan", view=view, error=error, form=blank)

        def _plan_post(self) -> None:
            form = {
                key: self._req.form.get(key, "") for key in ("asset", "quantity", "day", "proceeds")
            }
            try:
                result = hypothetical(
                    desk, form["asset"], form["quantity"], form["day"], form["proceeds"]
                )
            except DeskError as exc:
                self._plan(str(exc), None, form)
                return
            self._plan("", result, form)

        def _ready(self, query: Mapping[str, List[str]]) -> None:
            calc_jobs.serve_ready(self, desk, _year(_field(query, "tax_year")), False)

        def _ready_print(self, query: Mapping[str, List[str]]) -> None:
            calc_jobs.serve_ready(self, desk, _year(_field(query, "tax_year")), True)

        def _ready_csv(self, query: Mapping[str, List[str]]) -> None:
            calc_jobs.serve_ready_csv(self, desk, _year(_field(query, "tax_year")))

        def _ready_threshold(self) -> None:
            form = self._req.form
            year = _year(form.get("tax_year", ""))
            save_threshold(desk.root, form.get("threshold", ""))
            record(desk.root, self._actor(), "Saved the ready-to-file threshold.", "override")
            self._redirect(f"/ready?tax_year={year}")

        def _matches(self) -> None:
            query = parse_qs(urlparse(self.path).query)
            year = _year(_field(query, "tax_year"))
            view = match_view(desk)
            extra = match_lines(desk, year)
            view["matching"] = extra["matching"]
            view["match_error"] = extra["error"]
            self._page("matches.html", "Matches", section="matches", view=view, tax_year=year)

        def _audit(self) -> None:
            from .events import read_events  # pylint: disable=import-outside-toplevel

            self._page(
                "audit.html",
                "Audit",
                section="audit",
                view={
                    "events": list(reversed(read_events(desk.root))),
                    "changes": desk.change_log(),
                    "backups": list_backups(desk.root),
                    "retention": retention_count(desk.root),
                },
            )

        def _audit_undo(self) -> None:
            row_id = self._req.form.get("row_id", "")
            latest = None
            for entry in desk.change_log():
                if entry.get("row_id") == row_id:
                    latest = entry
            if latest is not None:
                desk.reclassify(
                    row_id,
                    str(latest.get("before_type") or ""),
                    "Undo the latest change.",
                    self._actor(),
                    "",
                    True,
                )
                append_event(
                    desk.root, "undo", self._actor(), "A change was undone.", {"row": row_id}
                )
            self._redirect("/audit")

        def _audit_backup(self) -> None:
            backup_now(desk.root, "manual", self._actor())
            self._redirect("/audit")

        def _audit_restore(self) -> None:
            restore_backup(desk.root, self._req.form.get("name", ""), self._actor())
            self._redirect("/audit")

        def _audit_retention(self) -> None:
            save_retention(desk.root, self._req.form.get("count", ""))
            self._redirect("/audit")

        def _losses(self, query: Mapping[str, List[str]]) -> None:
            from .box_inputs import load_rtt  # pylint: disable=import-outside-toplevel
            from .losses import load_opening  # pylint: disable=import-outside-toplevel

            self._page(
                "losses.html",
                "Losses",
                section="losses",
                view={
                    "rows": schedule(desk),
                    "opening": load_opening(desk.root),
                    "rtt": load_rtt(desk.root),
                },
                error=_field(query, "error"),
            )

        def _losses_save(self) -> None:
            form = self._req.form
            who = self._actor()
            try:
                if form.get("rtt"):
                    save_rtt(
                        desk.root,
                        form.get("rtt_year", ""),
                        form.get("rtt_filed", ""),
                        form.get("rtt_result", ""),
                        form.get("rtt_tax_paid", ""),
                    )
                    record(desk.root, who, "Saved a Real Time Transaction entry.", "override")
                elif form.get("claim_year"):
                    save_claim(desk.root, form.get("claim_year", ""), form.get("claim_status", ""))
                    record(desk.root, who, "Saved a loss claim status.", "override")
                else:
                    save_opening(desk.root, form.get("year", ""), form.get("amount", ""))
                    record(desk.root, who, "Saved opening losses.", "override")
            except DeskError as exc:
                self._redirect("/losses?error=" + quote(str(exc)))
                return
            append_event(
                desk.root,
                "losses",
                who,
                "Loss figures were saved.",
                {"year": form.get("claim_year") or form.get("year", "")},
            )
            self._redirect("/losses")

        def _defi(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            self._page(
                "defi.html",
                "DeFi",
                section="defi",
                view={"rows": pending_preview(desk, year), "year": year},
            )

        def _cost(self) -> None:
            rows = desk.all_rows()
            self._page(
                "cost.html",
                "Cost basis",
                section="cost",
                view={"assets": trace_rows(rows), "count": len(rows)},
            )

        def _matches_run(self) -> None:
            actor = self._actor()
            apply_auto_matches(desk, actor)
            self._redirect("/matches")

        def _matches_decide(self) -> None:
            form = self._req.form
            decide(
                desk,
                form.get("out_id", ""),
                form.get("in_id", ""),
                form.get("action", ""),
                self._actor(),
            )
            self._redirect("/matches")

        def _matches_settings(self) -> None:
            save_settings(desk.root, self._req.form)
            self._redirect("/matches")

        def _actor(self) -> str:
            return actor_for(
                self.headers,
                self._req.client,
                host=self._req.host_name,
                session_user=self._req.session.user,
            )

        def _sync(self) -> None:
            self._page(
                "sync.html",
                "Sync",
                section="sync",
                secrets=secrets_present(desk),
                extra=extra_status(desk),
            )

        def _sync_ethereum(self) -> None:
            import_ethereum(
                desk, self._req.form.get("address", ""), self._req.form.get("api_key", "")
            )
            self._redirect("/transactions?imported=ethereum")

        def _sync_kraken(self) -> None:
            import_kraken(
                desk, self._req.form.get("api_key", ""), self._req.form.get("api_secret", "")
            )
            self._redirect("/transactions?imported=kraken")

        def _sync_evm(self) -> None:
            form = self._req.form
            import_evm(
                desk,
                form.get("address", ""),
                form.get("chain", "base"),
                form.get("api_key", ""),
                form.get("explorer_url", ""),
                form.get("chain_id", ""),
                form.get("symbol", ""),
            )
            self._redirect("/transactions?imported=evm")

        def _sync_solana(self) -> None:
            form = self._req.form
            import_solana(desk, form.get("address", ""), form.get("rpc_url", ""))
            self._redirect("/transactions?imported=solana")

        def _sync_kucoin(self) -> None:
            form = self._req.form
            import_kucoin(
                desk,
                form.get("api_key", ""),
                form.get("api_secret", ""),
                form.get("passphrase", ""),
            )
            self._redirect("/transactions?imported=kucoin")

        def _sync_coinbase(self) -> None:
            form = self._req.form
            import_coinbase(desk, form.get("api_key", ""), form.get("api_secret", ""))
            self._redirect("/transactions?imported=coinbase")

        def _sync_revolut(self) -> None:
            filename, payload = _uploaded_file(self.headers.get("Content-Type", ""), self._req.raw)
            import_revolut_csv(desk, filename, payload)
            self._redirect("/transactions?imported=revolut")

        def _report_csv(self, query: Mapping[str, List[str]]) -> None:
            year = _year(_field(query, "tax_year"))
            body = desk.report_csv(year).encode("utf-8")
            self._send(200, body, "text/csv; charset=utf-8", f"bittytax-{year}.csv")

        def _config(self) -> None:
            self._page(
                "config.html",
                "Config",
                section="config",
                config=config_snapshot(desk.wallets_path),
                rule_years=list_rule_years(),
                lists=config_lists(desk),
                tag_years=tag_years(),
                desk_settings=page_model(desk.root),
                user_rules=load_rules(desk.root),
            )

        def _about(self) -> None:
            self._page("about.html", "About", section="about")

        def _page(self, template: str, title: str, **context: Any) -> None:
            context.setdefault("section", "")
            context.setdefault("error", "")
            context.setdefault("saved", "saved" in parse_qs(urlparse(self.path).query))
            context.setdefault("imported", _field(parse_qs(urlparse(self.path).query), "imported"))
            self._identity(context)
            body = _ENV.get_template(template).render(title=title, **context)
            self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

        def _error_page(self, message: str) -> None:
            context: Dict[str, Any] = {"title": "Problem", "section": "", "error": message}
            self._identity(context)
            body = _ENV.get_template("error.html").render(**context)
            self._send(400, body.encode("utf-8"), "text/html; charset=utf-8")

        def _identity(self, context: Dict[str, Any]) -> None:
            context.setdefault("csrf", self._req.session.csrf)
            context.setdefault("signed_in", bool(self._req.session.user))
            context.setdefault("actor", self._req.session.user)
            context.setdefault("health_count", calc_jobs.nav_count(desk))
            context.setdefault("accountant_review", [])
            context.setdefault("glossary", GLOSSARY)
            context.setdefault("years", supported_years())
            context.setdefault("hideable_pages", HIDEABLE)
            context["nav_groups"] = nav_groups(
                load_settings(desk.root).get("hidden_pages") or [],
                str(context.get("section") or ""),
            )
            if "tax_year" not in context:
                context["tax_year"] = tax_year_containing(date.today())
            context["basis_badge"] = _basis_badge(desk.root, context.get("tax_year"))
            context["initials"] = initials(context["actor"] if context.get("signed_in") else "")
            context["year_action"] = _year_action(urlparse(self.path).path)
            context["year_keep"] = _year_keep(parse_qs(urlparse(self.path).query))

        def _static(self, path: str) -> None:
            name = path[len("/static/") :]
            if not name or "/" in name or name.startswith("."):
                self._plain(404, "Not found.")
                return
            file_path = _STATIC / name
            if not file_path.is_file():
                self._plain(404, "Not found.")
                return
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if name.endswith(".js"):
                mime = "text/javascript; charset=utf-8"
            elif name.endswith(".css"):
                mime = "text/css; charset=utf-8"
            self._send(200, file_path.read_bytes(), mime)

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self._security_headers()
            self._cookie_header()
            self.end_headers()

        def _plain(self, status: int, message: str) -> None:
            self._send(status, message.encode("utf-8"), "text/plain; charset=utf-8")

        def _send(self, status: int, body: bytes, content_type: str, download: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self._security_headers()
            self._cookie_header()
            self.end_headers()
            calc_jobs.write_quietly(self.wfile, body)

        def _cookie_header(self) -> None:
            if self._req.cookie_out:
                self.send_header("Set-Cookie", self._req.cookie_out)

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'")
            self.send_header("Cache-Control", "no-store")

        def _body(self) -> bytes:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length < 0 or length > _MAX_BODY:
                raise DeskError("That upload is larger than 64 MB.")
            return self.rfile.read(length)

    return Handler


def _first(parsed: Mapping[str, List[str]], key: str) -> str:
    values = parsed.get(key, [])
    return values[0] if values else ""


def _year_action(path: str) -> str:
    kept = {
        "/",
        "/report",
        "/health",
        "/review",
        "/koinly",
        "/exchanges",
        "/plan",
        "/ready",
        "/ready/print",
        "/income",
        "/futures",
        "/missing-cost",
        "/matches",
        "/queues",
        "/wallets",
        "/reports",
        "/reports/ledgers",
        "/reports/compare",
        "/reports/complete",
        "/reports/bridge",
        "/harvest",
        "/nfts",
        "/enquiry",
    }
    if path in kept:
        return path
    return "/report"


def _year_keep(query: Mapping[str, List[str]]) -> List[Dict[str, str]]:
    kept = []
    for key in ("range", "run", "hq", "hsort", "hdir", "exchange", "as_at", "on"):
        value = _field(query, key)
        if value:
            kept.append({"key": key, "value": value})
    return kept


def _per_page(value: str) -> Optional[int]:
    if value in {"25", "50", "100"}:
        return int(value)
    return None


def _year(value: str) -> int:
    if not value:
        return DEFAULT_TAX_YEAR
    try:
        year = int(value)
    except ValueError as exc:
        raise DeskError("The tax year must be a number.") from exc
    allowed = {item["year"] for item in supported_years()}
    if year not in allowed:
        raise DeskError("That tax year is not one the calculator supports.")
    return year


def _basis_badge(root: Path, year: Any) -> str:
    try:
        return basis_name(root, int(year))
    except (TypeError, ValueError):
        return ""


def _page_number(value: str) -> int:
    if not value:
        return 1
    try:
        return max(1, int(value))
    except ValueError:
        return 1


def _field(query: Mapping[str, List[str]], key: str) -> str:
    values = query.get(key, [])
    return values[0].strip() if values else ""


def _form(content_type: str, body: bytes) -> Dict[str, str]:
    if "multipart/form-data" in content_type:
        _filename, fields, _file = _multipart(content_type, body)
        return fields
    parsed = parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
    return {key: values[0] for key, values in parsed.items() if values}


def _form_value(form: Mapping[str, str], key: str) -> str:
    return form.get(key, "")


def _listed_file(handler: Any) -> Optional[Tuple[str, bytes]]:
    content = str(handler.headers.get("Content-Type", ""))
    body = bytes(getattr(handler, "_req").raw)
    if "multipart/form-data" not in content:
        return None
    return _uploaded_file(content, body)


def _uploaded_file(content_type: str, body: bytes) -> Tuple[str, bytes]:
    _fields, files = _parts(content_type, body)
    uploaded = files.get("file")
    if uploaded is None and files:
        uploaded = next(iter(files.values()))
    if uploaded is None:
        raise DeskError("Choose a file to import.")
    filename, payload = uploaded
    return filename or "upload.csv", payload


def _multipart(content_type: str, body: bytes) -> Tuple[str, Dict[str, str], Optional[bytes]]:
    fields, files = _parts(content_type, body)
    if not files:
        return "", fields, None
    filename, payload = next(iter(files.values()))
    return filename, fields, payload


def _parts(content_type: str, body: bytes) -> Tuple[Dict[str, str], Dict[str, Tuple[str, bytes]]]:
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
