"""PDFs with several lines render with fpdf2 (made-up lines only)."""

import pytest

from bittytax.web import pack, report_io

pytest.importorskip("fpdf")

LINES = ["Sample summary", "Box 13.1: 3", "Box 13.4: 120.00", "A long line " * 30]


def test_report_io_pdf_with_many_lines() -> None:
    assert report_io.render_pdf(LINES).startswith(b"%PDF")


def test_pack_pdf_with_many_lines() -> None:
    body = pack.render_pdf(LINES)
    assert body is not None and body.startswith(b"%PDF")
