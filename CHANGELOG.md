# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.3.0]

### Added
- **The console grows into an observability console** — new views, all with a JSON twin:
  - **Field facets** (`GET /datasets/{id}/facets`) — top values per structured field and, for numeric
    fields such as a latency `ms` or a `status` code, the count/min/max/mean and p50/p90/p99
    percentiles (nearest-rank, no third-party numerics). Backed by a new pure `logsift.facets`.
  - **Saved alert rules** (`GET/POST /alerts`) — persisted rules evaluated live against a chosen
    dataset, showing fired/ok, the matching count and sample records. Three kinds: level-at-least-N,
    field match and message substring. New pure `logsift.alerts` plus an `alerts` table in the store.
  - **Dataset compare** (`GET /compare?a=&b=`) — diff two datasets (a deploy before and after): the
    change in volume and error rate, the error patterns that are new in B or resolved from A, the
    per-level distribution diff and the top movers. New pure `logsift.compare`.
  - **Message-template drill-down** (`GET /datasets/{id}/pattern?t=`) — every record behind a template,
    with its own mini-timeline, level breakdown and example payloads; linked from the dashboard.
  - **Timeline spike flags** — buckets whose volume or error count is a statistical outlier
    (mean + k·stdev) are highlighted on the timeline. New pure `logsift.insights`.
  - **Export** — the currently filtered view as JSONL (`/datasets/{id}/export.jsonl`) or CSV
    (`/datasets/{id}/export.csv`), honouring the same filter query params as the viewer.
  - A coherent top navigation (Datasets · Compare · Alerts) tying the console together.
- `logsift serve --no-seed` to skip seeding the sample dataset into an empty database.

### Changed
- The CLI core (parsers, filters, stats, models) is unchanged and still dependency-free; everything
  new lives in pure, independently tested modules and the optional `[web]` console.

## [0.2.0]

### Added
- **A web console** (`logsift serve`, the optional `[web]` extra):
  - Upload or paste JSON/text logs; they are parsed once and stored in SQLite.
  - A per-dataset dashboard: level breakdown, a timeline of volume with errors highlighted,
    the top message templates and top errors, and summary tiles.
  - An interactive viewer that filters by level, text (regex), structured field and time window,
    with pagination — reusing the same `FilterSpec`/`summarise` as the CLI.
  - A JSON twin of every view (`GET /datasets/{id}.json` with the same filters) — the console is
    also an API.
  - A `logsift.store.LogStore` (thread-safe SQLite) and a `logsift serve` command; a Dockerfile.
- `filter -c/--count` — print only the number of matching lines, like `grep -c` (exit code 1 when
  the count is zero).

### Changed
- The CLI remains dependency-free; the console is the optional `[web]` extra.

## [0.1.0]

### Added
- Filter JSON-lines and plain-text logs by level, time window, regex and fields.
- `stats` summary with level counts, top message templates and time buckets.
- Pretty / raw / JSON output, gzip and stdin support; zero dependencies.
