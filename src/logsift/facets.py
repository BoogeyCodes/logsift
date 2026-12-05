"""Field facets and numeric percentiles over a batch of records.

This module is pure and has no dependency beyond the core models. Given a list of
:class:`~logsift.models.Record` it answers two questions the dashboard and the CLI
both want to ask of structured logs:

* **What are the common values of each field?** — for scalar fields such as
  ``status``, an endpoint or a ``job`` name, the top values and how often each occurs.
* **How is a numeric field distributed?** — for fields such as a latency ``ms`` or a
  ``status`` code, the count/min/max/mean and the p50/p90/p99 percentiles, using a
  nearest-rank estimate implemented here (no third-party numerics).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from math import ceil
from typing import Any

from logsift.models import Record

# Percentiles reported for every numeric field.
PERCENTILES: tuple[int, ...] = (50, 90, 99)


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile of ``values`` for ``q`` in ``[0, 100]``.

    The values need not be sorted. With ``n`` samples the rank is
    ``ceil(q/100 * n)``, clamped to ``[1, n]``, and the value at that one-based
    rank is returned. ``percentile(xs, 50)`` is therefore a median that always
    lands on a real sample, which is what you want for latencies.
    """
    if not values:
        raise ValueError("percentile() needs at least one value")
    if q < 0 or q > 100:
        raise ValueError("percentile q must be between 0 and 100")
    ordered = sorted(values)
    n = len(ordered)
    rank = ceil(q / 100.0 * n)
    rank = max(1, min(rank, n))
    return float(ordered[rank - 1])


@dataclass(slots=True)
class ValueCount:
    """One value of a field and how many records carried it."""

    value: str
    count: int


@dataclass(slots=True)
class FieldFacet:
    """Top values of a single scalar field across the records."""

    name: str
    present: int
    distinct: int
    top: list[ValueCount] = dc_field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.name,
            "present": self.present,
            "distinct": self.distinct,
            "top": [{"value": v.value, "count": v.count} for v in self.top],
        }


@dataclass(slots=True)
class NumericFacet:
    """Distribution of a numeric field: count/min/max/mean and percentiles."""

    name: str
    count: int
    min: float
    max: float
    mean: float
    percentiles: dict[int, float] = dc_field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.name,
            "count": self.count,
            "min": self.min,
            "max": self.max,
            "mean": self.mean,
            "percentiles": {f"p{p}": v for p, v in self.percentiles.items()},
        }


@dataclass(slots=True)
class Facets:
    """The field facets and numeric distributions for a batch of records."""

    total: int = 0
    fields: list[FieldFacet] = dc_field(default_factory=list)
    numeric: list[NumericFacet] = dc_field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "fields": [f.to_dict() for f in self.fields],
            "numeric": [n.to_dict() for n in self.numeric],
        }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) or value is None


def _render(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def compute_facets(
    records: Iterable[Record],
    *,
    top: int = 8,
    max_fields: int = 24,
    min_numeric: int = 2,
) -> Facets:
    """Compute per-field top values and numeric distributions.

    * A field contributes to :attr:`Facets.fields` when it holds scalar values on
      at least one record; its ``top`` lists the most common values.
    * A field contributes to :attr:`Facets.numeric` when every value it holds is a
      real number (``int``/``float``, not ``bool``) and it appears at least
      ``min_numeric`` times.

    ``max_fields`` caps how many facets are returned, most-present first, so a log
    with a long tail of rare keys does not produce an unreadable wall.
    """
    counts: dict[str, Counter[str]] = {}
    present: Counter[str] = Counter()
    numbers: dict[str, list[float]] = {}
    numeric_only: dict[str, bool] = {}
    total = 0

    for record in records:
        total += 1
        for key, value in record.fields.items():
            if not _is_scalar(value):
                continue
            present[key] += 1
            counts.setdefault(key, Counter())[_render(value)] += 1
            if _is_number(value):
                numbers.setdefault(key, []).append(float(value))
                numeric_only.setdefault(key, True)
            else:
                numeric_only[key] = False

    facets = Facets(total=total)
    ordered_fields = sorted(present.items(), key=lambda kv: (-kv[1], kv[0]))
    for name, seen in ordered_fields[:max_fields]:
        counter = counts[name]
        facets.fields.append(
            FieldFacet(
                name=name,
                present=seen,
                distinct=len(counter),
                top=[ValueCount(value=v, count=n) for v, n in counter.most_common(top)],
            )
        )

    for name in sorted(numbers, key=lambda k: (-present[k], k)):
        values = numbers[name]
        if not numeric_only.get(name, False) or len(values) < min_numeric:
            continue
        facets.numeric.append(
            NumericFacet(
                name=name,
                count=len(values),
                min=min(values),
                max=max(values),
                mean=sum(values) / len(values),
                percentiles={p: percentile(values, p) for p in PERCENTILES},
            )
        )

    return facets
