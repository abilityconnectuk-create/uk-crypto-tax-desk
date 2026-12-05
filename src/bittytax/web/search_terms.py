# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Simple quoted-aware search term handling for transaction searches."""

from __future__ import annotations

from typing import List


def terms(query: str) -> List[str]:
    """Split a query into lower-cased terms, keeping quoted phrases together."""
    result: List[str] = []
    buf: List[str] = []
    in_quote = False
    for char in query:
        if char == '"':
            in_quote = not in_quote
        elif char.isspace() and not in_quote:
            if buf:
                result.append("".join(buf).casefold())
                buf = []
        else:
            buf.append(char)
    if buf:
        result.append("".join(buf).casefold())
    return result


def matches(haystack: str, query: str) -> bool:
    """Return True when every term of the query appears in the haystack."""
    hay = haystack.casefold()
    return all(term in hay for term in terms(query))
