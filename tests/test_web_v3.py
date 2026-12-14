import csv
import io
import json

from fastapi.testclient import TestClient

from logsift.web import create_app

PASTE = """\
{"ts":"2025-03-10T09:00:01Z","level":"info","msg":"GET /api/orders 200","status":200,"ms":10}
{"ts":"2025-03-10T09:00:02Z","level":"info","msg":"GET /api/orders 200","status":200,"ms":20}
{"ts":"2025-03-10T09:00:03Z","level":"error","msg":"timeout contacting inventory","status":500,"ms":1200}
{"ts":"2025-03-10T09:00:04Z","level":"error","msg":"timeout contacting inventory","status":500,"ms":1300}
{"ts":"2025-03-10T09:00:05Z","level":"warn","msg":"slow query","ms":800}
"""

SECOND = """\
{"ts":"2025-03-10T10:00:01Z","level":"info","msg":"GET /api/orders 200","status":200}
{"ts":"2025-03-10T10:00:02Z","level":"error","msg":"null reference in checkout","status":500}
{"ts":"2025-03-10T10:00:03Z","level":"error","msg":"null reference in checkout","status":500}
"""


def client() -> TestClient:
    return TestClient(create_app(":memory:", seed=False))


def with_one() -> TestClient:
    c = client()
    c.post("/datasets", data={"name": "first", "content": PASTE})
    return c


def with_two() -> TestClient:
    c = with_one()
    c.post("/datasets", data={"name": "second", "content": SECOND})
    return c


# --- navigation -----------------------------------------------------------

def test_top_nav_links_present():
    page = with_one().get("/datasets/1")
    assert 'href="/compare"' in page.text
    assert 'href="/alerts"' in page.text


# --- facets ---------------------------------------------------------------

def test_facets_page_renders():
    page = with_one().get("/datasets/1/facets")
    assert page.status_code == 200
    assert "Field facets" in page.text
    assert "percentiles" in page.text.lower()


def test_facets_json_numeric_percentiles():
    data = with_one().get("/datasets/1/facets.json").json()
    ms = next(n for n in data["numeric"] if n["field"] == "ms")
    assert ms["count"] == 5
    assert set(ms["percentiles"]) == {"p50", "p90", "p99"}
    status = next(f for f in data["fields"] if f["field"] == "status")
    assert status["present"] == 4


def test_facets_respects_filter():
    data = with_one().get("/datasets/1/facets.json", params={"level": "error"}).json()
    assert data["total"] == 2
    ms = next(n for n in data["numeric"] if n["field"] == "ms")
    assert ms["min"] == 1200


def test_facets_bad_regex_is_400():
    assert with_one().get("/datasets/1/facets", params={"q": "("}).status_code == 400


# --- export ---------------------------------------------------------------

def test_export_jsonl_content_and_headers():
    resp = with_one().get("/datasets/1/export.jsonl")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/x-ndjson")
    assert "attachment" in resp.headers["content-disposition"]
    assert "first-1.jsonl" in resp.headers["content-disposition"]
    lines = [line for line in resp.text.splitlines() if line.strip()]
    assert len(lines) == 5
    assert json.loads(lines[0])["level"] == "INFO"


def test_export_csv_honours_filter():
    resp = with_one().get("/datasets/1/export.csv", params={"level": "error"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == ["line", "timestamp", "level", "source", "message", "fields"]
    body = rows[1:]
    assert len(body) == 2
    assert all(r[2] == "ERROR" for r in body)


def test_export_unknown_dataset_404():
    assert with_one().get("/datasets/999/export.csv").status_code == 404


# --- pattern drill-down ---------------------------------------------------

def test_pattern_page_shows_matching_records():
    page = with_one().get("/datasets/1/pattern", params={"t": "timeout contacting inventory"})
    assert page.status_code == 200
    assert "Matches" in page.text
    # both error lines share the template
    assert "contacting inventory" in page.text


def test_pattern_with_no_match():
    page = with_one().get("/datasets/1/pattern", params={"t": "nothing like this"})
    assert page.status_code == 200
    assert "No records match this pattern" in page.text


def test_dashboard_links_to_pattern():
    page = with_one().get("/datasets/1")
    assert "/datasets/1/pattern?t=" in page.text


# --- compare --------------------------------------------------------------

def test_compare_form_without_params():
    page = with_two().get("/compare")
    assert page.status_code == 200
    assert "Compare two datasets" in page.text


def test_compare_page_shows_deltas():
    page = with_two().get("/compare", params={"a": "1", "b": "2"})
    assert page.status_code == 200
    assert "New error patterns" in page.text
    assert "null reference in checkout" in page.text


def test_compare_json():
    data = with_two().get("/compare.json", params={"a": "1", "b": "2"}).json()
    assert data["a"]["id"] == 1
    assert data["b"]["id"] == 2
    new = {t["template"] for t in data["new_error_templates"]}
    assert "null reference in checkout" in new


def test_compare_bad_ids_is_400():
    assert with_two().get("/compare.json", params={"a": "x", "b": "2"}).status_code == 400


def test_compare_unknown_dataset_404():
    assert with_two().get("/compare", params={"a": "1", "b": "999"}).status_code == 404


# --- alerts ---------------------------------------------------------------

def test_alerts_page_empty():
    page = with_one().get("/alerts")
    assert page.status_code == 200
    assert "No rules yet" in page.text


def test_add_rule_then_see_it_fire():
    c = with_one()
    created = c.post(
        "/alerts",
        data={"name": "500s", "kind": "where_count", "threshold": "1", "field": "status", "value": "500"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    page = c.get("/alerts", params={"dataset": "1"})
    assert "500s" in page.text
    assert "FIRED" in page.text


def test_add_level_rule_not_firing():
    c = with_one()
    c.post("/alerts", data={"name": "many fatals", "kind": "level_count", "threshold": "5", "level": "fatal"})
    page = c.get("/alerts", params={"dataset": "1"})
    assert "many fatals" in page.text
    # 0 fatals in PASTE, threshold 5 -> ok
    assert "ok" in page.text


def test_invalid_rule_is_rejected_with_400():
    bad = with_one().post("/alerts", data={"name": "x", "kind": "level_count", "threshold": "1", "level": "nope"})
    assert bad.status_code == 400
    assert "valid level" in bad.text


def test_delete_rule():
    c = with_one()
    c.post("/alerts", data={"name": "tmp", "kind": "message_count", "threshold": "1", "needle": "timeout"})
    c.post("/alerts/1/delete", data={"dataset": "1"}, follow_redirects=False)
    page = c.get("/alerts")
    assert "tmp" not in page.text


def test_alerts_json():
    c = with_one()
    c.post("/alerts", data={"name": "500s", "kind": "where_count", "threshold": "1", "field": "status", "value": "500"})
    data = c.get("/alerts.json", params={"dataset": "1"}).json()
    assert data["dataset"]["id"] == 1
    assert data["results"][0]["fired"] is True
    assert data["results"][0]["count"] == 2
