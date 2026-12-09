"""Compare two datasets — a deploy before and after, say — and describe the delta.

Pure and dependency-free. :func:`compare` takes the records of a baseline ``A`` and
a candidate ``B`` and returns a :class:`CompareResult`: the change in volume and in
error rate, the error templates that are *new* in B (and the ones that *disappeared*
from A), the per-level distribution diff, and the templates that moved the most.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from logsift.models import Level, Record
from logsift.stats import Summary, summarise


@dataclass(slots=True)
class LevelDelta:
    level: str
    a: int
    b: int

    @property
    def delta(self) -> int:
        return self.b - self.a

    def to_dict(self) -> dict[str, Any]:
        return {"level": self.level, "a": self.a, "b": self.b, "delta": self.delta}


@dataclass(slots=True)
class TemplateDelta:
    template: str
    a: int
    b: int

    @property
    def delta(self) -> int:
        return self.b - self.a

    def to_dict(self) -> dict[str, Any]:
        return {"template": self.template, "a": self.a, "b": self.b, "delta": self.delta}


@dataclass(slots=True)
class CompareResult:
    """The full diff between two datasets."""

    a_total: int = 0
    b_total: int = 0
    a_errors: int = 0
    b_errors: int = 0
    a_error_rate: float = 0.0
    b_error_rate: float = 0.0
    new_error_templates: list[TemplateDelta] = dc_field(default_factory=list)
    gone_error_templates: list[TemplateDelta] = dc_field(default_factory=list)
    level_deltas: list[LevelDelta] = dc_field(default_factory=list)
    top_movers: list[TemplateDelta] = dc_field(default_factory=list)

    @property
    def total_delta(self) -> int:
        return self.b_total - self.a_total

    @property
    def error_rate_delta(self) -> float:
        return self.b_error_rate - self.a_error_rate

    def to_dict(self) -> dict[str, Any]:
        return {
            "a_total": self.a_total,
            "b_total": self.b_total,
            "total_delta": self.total_delta,
            "a_errors": self.a_errors,
            "b_errors": self.b_errors,
            "a_error_rate": self.a_error_rate,
            "b_error_rate": self.b_error_rate,
            "error_rate_delta": self.error_rate_delta,
            "new_error_templates": [t.to_dict() for t in self.new_error_templates],
            "gone_error_templates": [t.to_dict() for t in self.gone_error_templates],
            "level_deltas": [d.to_dict() for d in self.level_deltas],
            "top_movers": [t.to_dict() for t in self.top_movers],
        }


def _error_count(summary: Summary) -> int:
    return summary.by_level.get(Level.ERROR, 0) + summary.by_level.get(Level.FATAL, 0)


def _rate(part: int, whole: int) -> float:
    return (100.0 * part / whole) if whole else 0.0


def compare(a_records: Iterable[Record], b_records: Iterable[Record], *, top: int = 10) -> CompareResult:
    """Diff baseline ``A`` against candidate ``B``."""
    a = summarise(a_records)
    b = summarise(b_records)

    a_err = _error_count(a)
    b_err = _error_count(b)

    result = CompareResult(
        a_total=a.total,
        b_total=b.total,
        a_errors=a_err,
        b_errors=b_err,
        a_error_rate=round(_rate(a_err, a.total), 2),
        b_error_rate=round(_rate(b_err, b.total), 2),
    )

    a_err_tpls = a.error_templates
    b_err_tpls = b.error_templates
    for tpl, n in b_err_tpls.most_common():
        if tpl not in a_err_tpls:
            result.new_error_templates.append(TemplateDelta(template=tpl, a=0, b=n))
    for tpl, n in a_err_tpls.most_common():
        if tpl not in b_err_tpls:
            result.gone_error_templates.append(TemplateDelta(template=tpl, a=n, b=0))

    levels = sorted(set(a.by_level) | set(b.by_level), reverse=True)
    for level in levels:
        name = level.name if level is not Level.UNKNOWN else "UNKNOWN"
        result.level_deltas.append(
            LevelDelta(level=name, a=a.by_level.get(level, 0), b=b.by_level.get(level, 0))
        )

    all_templates = set(a.templates) | set(b.templates)
    movers = [
        TemplateDelta(template=tpl, a=a.templates.get(tpl, 0), b=b.templates.get(tpl, 0))
        for tpl in all_templates
    ]
    movers.sort(key=lambda m: (-abs(m.delta), m.template))
    result.top_movers = [m for m in movers if m.delta != 0][:top]

    return result
