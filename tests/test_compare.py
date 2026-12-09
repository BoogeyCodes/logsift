from logsift.compare import compare
from logsift.models import Level, Record
from logsift.parsers import parse_lines

BEFORE = [
    '{"level":"info","message":"GET /api/orders 200"}',
    '{"level":"info","message":"GET /api/orders 200"}',
    '{"level":"error","message":"timeout contacting inventory"}',
]
AFTER = [
    '{"level":"info","message":"GET /api/orders 200"}',
    '{"level":"error","message":"null reference in checkout"}',
    '{"level":"error","message":"null reference in checkout"}',
    '{"level":"error","message":"null reference in checkout"}',
]


def test_totals_and_error_rate_delta():
    result = compare(parse_lines(BEFORE), parse_lines(AFTER))
    assert result.a_total == 3
    assert result.b_total == 4
    assert result.total_delta == 1
    # A: 1/3 errors ~ 33.33%, B: 3/4 = 75%
    assert result.a_error_rate == round(100 / 3, 2)
    assert result.b_error_rate == 75.0
    assert result.error_rate_delta > 0


def test_new_and_gone_error_templates():
    result = compare(parse_lines(BEFORE), parse_lines(AFTER))
    new = {t.template for t in result.new_error_templates}
    gone = {t.template for t in result.gone_error_templates}
    assert "null reference in checkout" in new
    assert "timeout contacting inventory" in gone


def test_level_deltas_cover_both_sides():
    result = compare(parse_lines(BEFORE), parse_lines(AFTER))
    by_level = {d.level: d for d in result.level_deltas}
    assert by_level["ERROR"].a == 1
    assert by_level["ERROR"].b == 3
    assert by_level["ERROR"].delta == 2
    assert by_level["INFO"].delta == -1


def test_top_movers_sorted_by_magnitude():
    result = compare(parse_lines(BEFORE), parse_lines(AFTER))
    assert result.top_movers
    deltas = [abs(m.delta) for m in result.top_movers]
    assert deltas == sorted(deltas, reverse=True)
    assert all(m.delta != 0 for m in result.top_movers)


def test_identical_datasets_have_no_movement():
    result = compare(parse_lines(BEFORE), parse_lines(BEFORE))
    assert result.total_delta == 0
    assert result.error_rate_delta == 0
    assert result.new_error_templates == []
    assert result.gone_error_templates == []
    assert result.top_movers == []


def test_empty_baseline():
    result = compare([], parse_lines(AFTER))
    assert result.a_total == 0
    assert result.a_error_rate == 0.0
    assert result.b_total == 4


def test_to_dict_is_json_friendly():
    data = compare(parse_lines(BEFORE), parse_lines(AFTER)).to_dict()
    assert data["total_delta"] == 1
    assert isinstance(data["new_error_templates"], list)
    assert "delta" in data["level_deltas"][0]


def test_fatal_counts_as_error_rate():
    before = [Record(raw="x", line_no=1, level=Level.INFO, message="ok")]
    after = [Record(raw="x", line_no=1, level=Level.FATAL, message="boom")]
    result = compare(before, after)
    assert result.b_errors == 1
    assert result.b_error_rate == 100.0
