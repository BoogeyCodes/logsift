import pytest

from logsift.facets import compute_facets, percentile
from logsift.models import Level, Record


def rec(**fields) -> Record:
    return Record(raw="x", line_no=1, source="t", level=Level.INFO, message="m", fields=fields)


def test_percentile_nearest_rank_on_one_to_ten():
    values = list(range(1, 11))  # 1..10
    assert percentile(values, 50) == 5
    assert percentile(values, 90) == 9
    assert percentile(values, 99) == 10
    assert percentile(values, 100) == 10


def test_percentile_is_order_independent():
    assert percentile([9, 1, 5, 3, 7], 50) == 5


def test_percentile_single_value():
    assert percentile([42.0], 50) == 42.0
    assert percentile([42.0], 99) == 42.0


def test_percentile_rejects_empty_and_out_of_range():
    with pytest.raises(ValueError):
        percentile([], 50)
    with pytest.raises(ValueError):
        percentile([1, 2, 3], 150)


def test_field_facet_top_values_and_counts():
    records = [rec(status=200), rec(status=200), rec(status=500), rec(endpoint="/a")]
    facets = compute_facets(records)
    assert facets.total == 4
    status = next(f for f in facets.fields if f.name == "status")
    assert status.present == 3
    assert status.distinct == 2
    assert status.top[0].value == "200"
    assert status.top[0].count == 2


def test_numeric_facet_percentiles_for_latency():
    records = [rec(ms=v) for v in range(1, 101)]  # 1..100
    facets = compute_facets(records)
    ms = next(n for n in facets.numeric if n.name == "ms")
    assert ms.count == 100
    assert ms.min == 1
    assert ms.max == 100
    assert ms.mean == pytest.approx(50.5)
    assert ms.percentiles[50] == 50
    assert ms.percentiles[90] == 90
    assert ms.percentiles[99] == 99


def test_mixed_field_is_not_treated_as_numeric():
    records = [rec(code=200), rec(code="n/a"), rec(code=404)]
    facets = compute_facets(records)
    assert all(n.name != "code" for n in facets.numeric)
    # but it is still a scalar facet
    assert any(f.name == "code" for f in facets.fields)


def test_booleans_are_not_numeric():
    records = [rec(ok=True), rec(ok=False), rec(ok=True)]
    facets = compute_facets(records)
    assert all(n.name != "ok" for n in facets.numeric)
    ok = next(f for f in facets.fields if f.name == "ok")
    assert {v.value for v in ok.top} == {"true", "false"}


def test_non_scalar_fields_are_ignored():
    records = [rec(payload={"a": 1}), rec(tags=[1, 2, 3])]
    facets = compute_facets(records)
    assert facets.fields == []


def test_max_fields_caps_output():
    records = [rec(**{f"k{i}": i}) for i in range(30)]
    facets = compute_facets(records, max_fields=5)
    assert len(facets.fields) == 5


def test_to_dict_shape():
    facets = compute_facets([rec(ms=10), rec(ms=20)])
    data = facets.to_dict()
    assert data["total"] == 2
    ms = next(n for n in data["numeric"] if n["field"] == "ms")
    assert "p50" in ms["percentiles"]
