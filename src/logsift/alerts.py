"""Saved alert rules and their evaluation against a batch of records.

Pure except for its use of the core models. An :class:`AlertRule` describes a
condition over a dataset; :func:`evaluate` runs it and returns an
:class:`AlertResult` saying whether it *fired*, the observed count, the threshold
it was compared against, and a handful of sample records that matched.

Three rule kinds cover the common cases:

* ``level_count``   — at least N records at a level or above (e.g. "≥5 ERROR").
* ``where_count``   — at least N records whose structured field equals a value
  (e.g. "≥3 records with ``status=500``"), with dotted keys for nested fields.
* ``message_count`` — at least N records whose message contains a substring
  (case-insensitive), e.g. "≥10 'timeout'".
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from logsift.models import Level, Record

KINDS = ("level_count", "where_count", "message_count")

_KIND_LABELS = {
    "level_count": "level count",
    "where_count": "field match",
    "message_count": "message match",
}


@dataclass(slots=True)
class AlertRule:
    """A saved condition over a dataset.

    Which of ``level``/``field``/``value``/``needle`` matter depends on ``kind``.
    ``id`` is assigned by the store when the rule is persisted.
    """

    name: str
    kind: str
    threshold: int = 1
    level: str | None = None
    field: str | None = None
    value: str | None = None
    needle: str | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown alert kind: {self.kind!r} (expected one of {', '.join(KINDS)})")
        if self.threshold < 1:
            raise ValueError("alert threshold must be at least 1")
        if self.kind == "level_count" and (not self.level or Level.parse(self.level) is Level.UNKNOWN):
            raise ValueError("level_count rule needs a valid level")
        if self.kind == "where_count" and not self.field:
            raise ValueError("where_count rule needs a field")
        if self.kind == "message_count" and not self.needle:
            raise ValueError("message_count rule needs a substring to match")

    @property
    def kind_label(self) -> str:
        return _KIND_LABELS.get(self.kind, self.kind)

    def describe(self) -> str:
        """A short human description such as ``"≥5 at ERROR or above"``."""
        if self.kind == "level_count":
            return f"≥{self.threshold} at {Level.parse(self.level).name} or above"
        if self.kind == "where_count":
            return f"≥{self.threshold} with {self.field}={self.value}"
        return f"≥{self.threshold} matching '{self.needle}'"

    def params_json(self) -> str:
        return json.dumps(
            {"level": self.level, "field": self.field, "value": self.value, "needle": self.needle}
        )

    @classmethod
    def from_row(cls, *, id: int, name: str, kind: str, threshold: int, params: str) -> AlertRule:
        data = json.loads(params) if params else {}
        return cls(
            name=name,
            kind=kind,
            threshold=threshold,
            level=data.get("level"),
            field=data.get("field"),
            value=data.get("value"),
            needle=data.get("needle"),
            id=id,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "threshold": self.threshold,
            "level": self.level,
            "field": self.field,
            "value": self.value,
            "needle": self.needle,
            "describe": self.describe(),
        }


@dataclass(slots=True)
class AlertResult:
    """The outcome of evaluating a rule against a set of records."""

    rule: AlertRule
    fired: bool
    count: int
    threshold: int
    samples: list[Record] = dc_field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule.to_dict(),
            "fired": self.fired,
            "count": self.count,
            "threshold": self.threshold,
            "samples": [r.to_dict() for r in self.samples],
        }


def _nested(fields: dict[str, Any], dotted_key: str) -> tuple[bool, Any]:
    value: Any = fields
    for part in dotted_key.split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def _matches(rule: AlertRule, record: Record) -> bool:
    if rule.kind == "level_count":
        threshold_level = Level.parse(rule.level)
        return record.level is not Level.UNKNOWN and record.level >= threshold_level
    if rule.kind == "where_count":
        found, value = _nested(record.fields, rule.field or "")
        if not found:
            return False
        if rule.value is None:
            return True
        return value == rule.value or str(value) == str(rule.value)
    if rule.kind == "message_count":
        needle = (rule.needle or "").lower()
        return needle in record.message.lower() or needle in record.raw.lower()
    return False  # pragma: no cover - guarded by __post_init__


def evaluate(rule: AlertRule, records: Iterable[Record], *, sample_limit: int = 5) -> AlertResult:
    """Count the records a rule matches and decide whether it fires."""
    count = 0
    samples: list[Record] = []
    for record in records:
        if _matches(rule, record):
            count += 1
            if len(samples) < sample_limit:
                samples.append(record)
    return AlertResult(
        rule=rule,
        fired=count >= rule.threshold,
        count=count,
        threshold=rule.threshold,
        samples=samples,
    )
