import pytest

from logsift.alerts import AlertRule, evaluate
from logsift.models import Level, Record
from logsift.parsers import parse_lines
from logsift.store import LogStore

SAMPLE = [
    '{"level":"info","message":"started"}',
    '{"level":"error","message":"timeout contacting inventory","status":500}',
    '{"level":"error","message":"timeout contacting inventory","status":500}',
    '{"level":"warn","message":"slow query","status":200}',
    '{"level":"fatal","message":"out of memory"}',
]


def records():
    return list(parse_lines(SAMPLE))


def test_level_count_fires_when_threshold_met():
    rule = AlertRule(name="errors", kind="level_count", threshold=2, level="error")
    result = evaluate(rule, records())
    # two ERROR + one FATAL are all >= ERROR
    assert result.count == 3
    assert result.fired is True
    assert result.threshold == 2


def test_level_count_does_not_fire_below_threshold():
    rule = AlertRule(name="fatals", kind="level_count", threshold=2, level="fatal")
    result = evaluate(rule, records())
    assert result.count == 1
    assert result.fired is False


def test_where_count_matches_field():
    rule = AlertRule(name="500s", kind="where_count", threshold=1, field="status", value="500")
    result = evaluate(rule, records())
    assert result.count == 2
    assert result.fired is True


def test_where_count_without_value_counts_presence():
    rule = AlertRule(name="has-status", kind="where_count", threshold=1, field="status")
    result = evaluate(rule, records())
    assert result.count == 3  # the two 500s and the 200


def test_message_count_is_case_insensitive_substring():
    rule = AlertRule(name="timeouts", kind="message_count", threshold=1, needle="TIMEOUT")
    result = evaluate(rule, records())
    assert result.count == 2
    assert result.fired is True


def test_samples_are_limited():
    rule = AlertRule(name="all", kind="level_count", threshold=1, level="trace")
    result = evaluate(rule, records(), sample_limit=2)
    assert len(result.samples) == 2
    assert all(isinstance(r, Record) for r in result.samples)


def test_invalid_rules_are_rejected():
    with pytest.raises(ValueError):
        AlertRule(name="x", kind="bogus", threshold=1)
    with pytest.raises(ValueError):
        AlertRule(name="x", kind="level_count", threshold=1, level="notalevel")
    with pytest.raises(ValueError):
        AlertRule(name="x", kind="where_count", threshold=1)
    with pytest.raises(ValueError):
        AlertRule(name="x", kind="message_count", threshold=1)
    with pytest.raises(ValueError):
        AlertRule(name="x", kind="level_count", threshold=0, level="error")


def test_describe_reads_naturally():
    assert AlertRule(name="x", kind="level_count", threshold=5, level="error").describe() == "≥5 at ERROR or above"
    assert "status=500" in AlertRule(name="x", kind="where_count", threshold=3, field="status", value="500").describe()


def test_rule_persistence_round_trip():
    store = LogStore(":memory:")
    rule = AlertRule(name="500s", kind="where_count", threshold=2, field="status", value="500")
    saved = store.add_rule(rule)
    assert saved.id is not None
    assert store.rule_count() == 1

    loaded = store.list_rules()[0]
    assert loaded.id == saved.id
    assert loaded.kind == "where_count"
    assert loaded.field == "status"
    assert loaded.value == "500"
    assert loaded.threshold == 2


def test_get_and_delete_rule():
    store = LogStore(":memory:")
    rule = store.add_rule(AlertRule(name="e", kind="level_count", threshold=1, level="error"))
    assert store.get_rule(rule.id).name == "e"
    assert store.delete_rule(rule.id) is True
    assert store.get_rule(rule.id) is None
    assert store.delete_rule(rule.id) is False


def test_evaluate_persisted_rule_against_dataset():
    store = LogStore(":memory:")
    ds = store.add_dataset("api", records(), "api.jsonl")
    rule = store.add_rule(AlertRule(name="500s", kind="where_count", threshold=2, field="status", value="500"))
    result = evaluate(rule, list(store.records(ds.id)))
    assert result.count == 2
    assert result.fired is True


def test_level_count_ignores_unknown_level():
    recs = [Record(raw="x", line_no=1, level=Level.UNKNOWN, message="no level")]
    rule = AlertRule(name="any", kind="level_count", threshold=1, level="trace")
    assert evaluate(rule, recs).count == 0
