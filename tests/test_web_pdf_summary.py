# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Regression test for hmrc-summary.pdf: the text in the PDF matches the figures (made-up data)."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import List

import pytest
from test_web_koinly_reports import _bundle, _make_pack, _make_rate

from bittytax.web.koinly_reports import sa108_totals
from bittytax.web.report_files import build_table, pdf_lines, render_download, with_mirror

pytest.importorskip("fpdf")
pypdf = pytest.importorskip("pypdf")

_BOXES = ("13.1", "13.2", "13.3", "13.4", "13.5", "13.7", "13.8", "45", "47", "53", "54")


def _pdf_text(body: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(body))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return re.sub(r"[ \t]+", " ", text)


def _mirror_bundle(root: Path) -> dict:
    _make_pack(root)
    _make_rate(root)
    bundle = with_mirror(_bundle(2025), root)
    assert "mirror" in bundle
    return bundle


def test_mirror_pdf_has_every_box_and_matches_the_figures(tmp_path: Path) -> None:
    bundle = _mirror_bundle(tmp_path)
    body = render_download("hmrc-summary", "pdf", bundle)
    assert body.startswith(b"%PDF")
    text = _pdf_text(body)
    assert len([line for line in text.splitlines() if line.strip()]) > 10
    for box in _BOXES:
        assert f"SA108 box {box}" in text, box
    for box, label, amount in sa108_totals(bundle["mirror"]):
        assert f"SA108 box {box} {label}: {amount}" in text
    assert "TR3 box 17 income: 10.00" in text
    capital = build_table("capital-gains", bundle)
    csv_totals = {row[11]: row[12] for row in capital["rows"] if row[0] == "total"}
    for box in ("13.4", "13.5"):
        assert f": {csv_totals[box]}" in text


def test_pdf_text_keeps_every_line_of_the_summary(tmp_path: Path) -> None:
    bundle = _mirror_bundle(tmp_path)
    lines: List[str] = pdf_lines("hmrc-summary", bundle)
    text = _pdf_text(render_download("hmrc-summary", "pdf", bundle)).replace("\n", " ")
    for line in lines:
        head = re.sub(r"\s+", " ", line).strip()[:30]
        assert head in text, head


def test_engine_year_pdf_renders_text() -> None:
    bundle = _bundle(2027)
    body = render_download("hmrc-summary", "pdf", bundle)
    text = _pdf_text(body)
    assert "HMRC summary. SA108 and TR3." in text
    assert "TR3 box 17 income" in text
