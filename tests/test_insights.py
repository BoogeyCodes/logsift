from datetime import datetime, timedelta, timezone

from logsift.insights import flag_spikes, spike_starts
from logsift.models import Level, Record
from logsift.stats import summarise

BASE = datetime(2025, 3, 10, 9, 0, tzinfo=timezone.utc)


def buckets(values):
    return {BASE + timedelta(minutes=i): v for i, v in enumerate(values)}


def test_volume_spike_is_flagged():
    # a flat baseline with one obvious burst
    b = buckets([2, 3, 2, 3, 2, 40, 3])
    spikes = flag_spikes(b, {}, k=2.0)
    assert len(spikes) == 1
    assert spikes[0].total == 40
    assert spikes[0].volume_spike is True
    assert spikes[0].kind == "volume"


def test_error_spike_is_flagged():
    vol = buckets([10, 10, 10, 10, 10, 10])
    err = buckets([0, 0, 1, 0, 9, 0])
    spikes = flag_spikes(vol, err, k=2.0)
    starts = {s.start for s in spikes}
    assert BASE + timedelta(minutes=4) in starts
    spike = next(s for s in spikes if s.start == BASE + timedelta(minutes=4))
    assert spike.error_spike is True


def test_too_few_buckets_flags_nothing():
    assert flag_spikes(buckets([1, 99]), {}, min_buckets=4) == []


def test_flat_series_has_no_spikes():
    assert flag_spikes(buckets([5, 5, 5, 5, 5, 5]), {}) == []


def test_higher_k_suppresses_marginal_spikes():
    b = buckets([2, 3, 2, 3, 2, 10])
    assert len(flag_spikes(b, {}, k=1.0)) >= 1
    assert flag_spikes(b, {}, k=6.0) == []


def test_spike_score_and_to_dict():
    spikes = flag_spikes(buckets([2, 2, 2, 2, 2, 50]), {}, k=2.0)
    assert spikes[0].score > 2.0
    data = spikes[0].to_dict()
    assert data["kind"] == "volume"
    assert "start" in data


def test_spike_starts_from_summary():
    recs = []
    for i in range(6):
        n = 40 if i == 5 else 2
        for _ in range(n):
            recs.append(Record(raw="x", line_no=1, level=Level.INFO, message="m",
                                timestamp=BASE + timedelta(minutes=i)))
    summary = summarise(recs, bucket=timedelta(minutes=1))
    flagged = spike_starts(summary, k=2.0)
    assert BASE + timedelta(minutes=5) in flagged
