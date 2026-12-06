"""Statistical spike detection over a bucketed timeline.

Pure and dependency-free. Given the per-bucket volume and error counts that
:func:`logsift.stats.summarise` produces, flag the buckets whose volume or error
count is an outlier — more than ``k`` standard deviations above the mean. The web
timeline highlights the flagged buckets so a burst of traffic or a cluster of
errors is obvious at a glance.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from math import sqrt
from typing import Any

from logsift.stats import Summary


@dataclass(slots=True)
class Spike:
    """A bucket flagged as a statistical outlier."""

    start: datetime
    total: int
    errors: int
    volume_spike: bool
    error_spike: bool
    score: float

    @property
    def kind(self) -> str:
        if self.volume_spike and self.error_spike:
            return "both"
        if self.error_spike:
            return "error"
        return "volume"

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "total": self.total,
            "errors": self.errors,
            "kind": self.kind,
            "score": round(self.score, 2),
        }


def _mean_std(values: list[float]) -> tuple[float, float]:
    n = len(values)
    if n == 0:
        return 0.0, 0.0
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n
    return mean, sqrt(variance)


def flag_spikes(
    buckets: Mapping[datetime, int],
    error_buckets: Mapping[datetime, int] | None = None,
    *,
    k: float = 2.0,
    min_buckets: int = 4,
) -> list[Spike]:
    """Return the buckets whose volume or error count is a ``k``-sigma outlier.

    A bucket is a *volume* spike when its total exceeds ``mean + k·stdev`` of all
    bucket totals, and an *error* spike when its error count exceeds the same bound
    computed over error counts. With fewer than ``min_buckets`` buckets the sample
    is too small to call anything an outlier, so nothing is flagged.
    """
    error_buckets = error_buckets or {}
    if len(buckets) < min_buckets:
        return []

    totals = [float(v) for v in buckets.values()]
    errs = [float(error_buckets.get(start, 0)) for start in buckets]
    t_mean, t_std = _mean_std(totals)
    e_mean, e_std = _mean_std(errs)
    t_threshold = t_mean + k * t_std
    e_threshold = e_mean + k * e_std

    spikes: list[Spike] = []
    for start in sorted(buckets):
        total = buckets[start]
        errors = error_buckets.get(start, 0)
        volume_spike = t_std > 0 and total > t_threshold
        error_spike = e_std > 0 and errors > 0 and errors > e_threshold
        if not (volume_spike or error_spike):
            continue
        score = 0.0
        if t_std > 0:
            score = max(score, (total - t_mean) / t_std)
        if e_std > 0 and errors:
            score = max(score, (errors - e_mean) / e_std)
        spikes.append(
            Spike(
                start=start,
                total=total,
                errors=errors,
                volume_spike=volume_spike,
                error_spike=error_spike,
                score=score,
            )
        )
    return spikes


def spike_starts(summary: Summary, *, k: float = 2.0) -> dict[datetime, Spike]:
    """Convenience wrapper: map each flagged bucket start to its :class:`Spike`."""
    return {s.start: s for s in flag_spikes(summary.buckets, summary.error_buckets, k=k)}
