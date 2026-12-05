"""Index of transaction rows for fast day-based lookups.

This module provides :class:`RowIndex`, which builds up front, in a single pass
over the rows, a mapping from day key to the rows relevant to that day, so
that repeated queries avoid an O(rows) scan per query.
"""

from typing import (
    Any,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
)

__all__ = ["RowIndex"]


class RowIndex:  # pylint: disable=too-few-public-methods
    """Ready-made index over a sequence of row mappings.

    The index is built in one pass. Each row is filed under its ``date``
    value and under the first ten characters of its ``timestamp`` value
    (at most once per key, in original order), and a frozen set of assets
    is ready-made for every position using the same rule as the original
    linear scan: the ``assets`` list plus the ``buy_asset``, ``sell_asset``
    and ``fee_asset`` fields, with empty strings discarded.
    """

    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """Build the index in a single pass over ``rows``."""
        self._rows: List[Mapping[str, Any]] = list(rows)
        self._dates: List[str] = []
        self._timestamps: List[str] = []
        self._types: List[str] = []
        self._assets: List[FrozenSet[str]] = []
        self._buckets: Dict[str, List[Tuple[int, Mapping[str, Any]]]] = {}

        for position, row in enumerate(self._rows):
            date_value = str(row.get("date", ""))
            timestamp_value = str(row.get("timestamp", ""))
            self._dates.append(date_value)
            self._timestamps.append(timestamp_value)
            self._types.append(str(row.get("type", "")))

            assets = set(row.get("assets") or [])
            assets.update(
                str(row.get(name, "") or "") for name in ("buy_asset", "sell_asset", "fee_asset")
            )
            assets.discard("")
            self._assets.append(frozenset(assets))

            keys: List[str] = [date_value] if date_value else []
            timestamp_day = timestamp_value[:10]
            if timestamp_day and timestamp_day != date_value:
                keys.append(timestamp_day)
            for key in keys:
                self._buckets.setdefault(key, []).append((position, row))

    def first_match(
        self,
        when: str,
        asset: str,
        types: Optional[Set[str]] = None,
    ) -> Optional[Mapping[str, Any]]:
        """Return the first row matching the given criteria, or ``None``.

        Behaviour is identical to a linear scan of the rows. When
        ``when[:10]`` is empty, every row is considered in order. When it
        is a partial day (fewer than ten characters, such as ``"2024-01"``),
        a linear scan with the original ``startswith`` rule is used, with
        exact ``date`` equality still applying. Otherwise the ready-made
        bucket for the day is consulted, which is equivalent because a
        ten-character prefix match is an equality test on the first ten
        characters.
        """
        day = when[:10]
        candidates: Iterable[int]
        if not day:
            candidates = range(len(self._rows))
        elif len(day) < 10:
            candidates = [
                position
                for position in range(len(self._rows))
                if self._dates[position] == day or self._timestamps[position].startswith(day)
            ]
        else:
            bucket = self._buckets.get(day)
            candidates = [position for position, _ in bucket] if bucket else []
        for position in candidates:
            if types is not None and self._types[position] not in types:
                continue
            if asset and asset not in self._assets[position]:
                continue
            return self._rows[position]
        return None
