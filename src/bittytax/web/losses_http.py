# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
# pylint: disable=protected-access
"""The losses page: opening losses, loss claims and the Real Time Transaction entry."""

from __future__ import annotations

from typing import Any, List, Mapping
from urllib.parse import quote

from .box_inputs import load_rtt, save_rtt
from .errors import DeskError
from .events import append_event
from .losses import load_opening, save_claim, save_opening, schedule
from .rule_versions import record


def _field(query: Mapping[str, List[str]], key: str) -> str:
    values = query.get(key, [])
    return values[0].strip() if values else ""


def show(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    """The losses page."""

    handler._page(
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


def save(handler: Any, desk: Any) -> None:
    """Save opening losses, a claim status or a Real Time Transaction entry."""
    form = handler._req.form
    who = handler._actor()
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
        handler._redirect("/losses?error=" + quote(str(exc)))
        return
    append_event(
        desk.root,
        "losses",
        who,
        "Loss figures were saved.",
        {"year": form.get("claim_year") or form.get("year", "")},
    )
    handler._redirect("/losses")
