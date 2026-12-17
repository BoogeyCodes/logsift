# logsift

[![CI](https://github.com/BoogeyCodes/logsift/actions/workflows/ci.yml/badge.svg)](https://github.com/BoogeyCodes/logsift/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB)
![CLI: no dependencies](https://img.shields.io/badge/CLI-no%20dependencies-success)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Filter and summarise application logs — from the terminal **or a web console**. Point it at
JSON-lines output from Serilog, pino, structlog, zap or a cloud agent, or at classic
`timestamp LEVEL message` text, and ask questions like *"what errored in the last 15 minutes?"* or
*"which messages dominate this file?"* without writing a `jq` pipeline.

```
$ logsift stats api.jsonl --bucket 5m --top 3

Lines:      11
Range:      2025-03-10T09:00:01+00:00  ->  2025-03-10T09:06:55+00:00
Span:       6m 54s

By level:
  DEBUG            1    9.1%  ##..................
  INFO             5   45.5%  #########...........
  WARN             2   18.2%  ####................
  ERROR            2   18.2%  ####................
  FATAL            1    9.1%  ##..................

Top errors (ERROR and above), 2 of 2:
        2  HTTP POST /api/payments responded #
        1  Unhandled exception, host is shutting down

Per 5m (total / errors):
  2025-03-10 09:00       10 / 2      ##############################
  2025-03-10 09:05        1 / 1      ###...........................
```

## The console

The same engine, in the browser. Paste logs or upload a file and get a dashboard — the level
breakdown, a timeline of volume with errors picked out in red, the message patterns behind the
noise, and the top errors — plus a viewer that filters by level, text (regex), structured field and
time window, live. It is an optional extra; the CLI stays dependency-free.

![The logsift console](docs/dashboard.png)

```bash
pip install "logsift[web]"
logsift serve                      # http://localhost:8000
```

Every view has a JSON twin — `GET /datasets/{id}.json?level=error&q=timeout&where=status=500` returns
the same filtered summary as the page — so the console doubles as an API. Run it with Docker:

```bash
docker build -t logsift . && docker run -p 8000:8000 -v "$PWD/data:/data" logsift
```

### An observability console (v0.3)

The console is now more than a dashboard. From any dataset you can open:

**Field facets** — the top values of every structured field, and for numeric fields such as a latency
`ms` or a `status` code, the full distribution: count, min/max/mean and **p50 / p90 / p99**
percentiles (nearest-rank, computed in-process — the CLI stays dependency-free).

![Field facets with latency percentiles](docs/facets.png)

**Dataset compare** — diff a baseline against a candidate, a deploy before and after. It surfaces the
change in volume and error rate, the error patterns that are **new** in B, the ones that
**disappeared** from A, the per-level distribution diff and the top movers.

![Compare two datasets](docs/compare.png)

**Saved alert rules** — save conditions (≥N at a level, ≥N where `field=value`, ≥N messages containing
text) and see which fire against a chosen dataset, live, with the matching count and sample records.

![Alert rules firing live](docs/alerts.png)

Plus **per-template drill-downs** (every record behind a message pattern, with its own timeline),
**timeline spike flags** (buckets whose volume or errors are a statistical outlier are highlighted),
and **export** of the currently filtered view as JSONL or CSV. Every one of these has a JSON twin.

## Why

Production debugging usually starts with a log file and a vague question. Log platforms answer
those questions well, but a surprising amount of time is spent on files that never reached one:
a `kubectl logs` dump, a `.log.gz` pulled from a server, a CI job's output. `logsift` is the
small, dependency-free tool for that gap. It understands both structured and unstructured logs,
normalises levels and timestamps, and streams, so it is comfortable with multi-gigabyte files.

## Install

```bash
pip install git+https://github.com/BoogeyCodes/logsift.git
```

Or clone and `pip install -e ".[dev]"` to hack on it. Python 3.10 or newer, no runtime dependencies.

## Usage

### Filtering

```bash
# everything at WARN or above
logsift app.log --level warn

# only these exact levels
logsift app.log --only error,fatal

# a time window: ISO timestamps or durations relative to now
logsift api.jsonl --since 15m
logsift api.jsonl --since 2025-03-10T09:00:00Z --until 2025-03-10T09:05:00Z

# regex include / exclude (repeatable, --grep is AND-ed), case-insensitive
logsift app.log -g timeout -g payments -v healthcheck -i

# match structured fields, including nested ones
logsift api.jsonl --where status=500 --where user.name=ann

# several files, gzip handled transparently, or stdin
logsift api.jsonl worker.log.gz --level error
kubectl logs deploy/web | logsift --since 5m --level warn

# just the count of matches, like grep -c (exit 1 when zero)
logsift api.jsonl --level error --count
```

Output formats:

| Flag            | Output                                                   |
| --------------- | -------------------------------------------------------- |
| default         | `timestamp LEVEL message key=value ...`, colour on a TTY |
| `--format raw`  | the original lines, untouched                            |
| `--format json` | one normalised JSON object per line, for piping to `jq`  |

Exit code is `0` when something matched, `1` when nothing did, `2` for usage or file errors,
which makes it usable in scripts: `logsift build.log --level error && exit 1`.

### Summarising

```bash
logsift stats app.log
logsift stats api.jsonl --bucket 1m          # per-minute totals and error counts
logsift stats api.jsonl --json | jq .top_errors
```

All filter flags work with `stats` too, so `logsift stats api.jsonl --where status=500 --bucket 5m`
shows *when* the 500s happened.

Messages are grouped by **template**: numbers, UUIDs, long hex strings and quoted strings are
replaced with placeholders, so `Processed order 118 in 571 ms` and `Processed order 119 in 494 ms`
count as one message. That is usually what you want when asking "what is this service mostly
saying?"

## What it understands

**JSON lines.** Any object per line. Timestamp, level and message are looked up under the usual
names (`timestamp`, `@timestamp`, `time`, `ts`, `@t`; `level`, `severity`, `lvl`, `@l`;
`message`, `msg`, `@mt`...). Remaining keys become fields you can `--where` on. Numeric levels
follow the pino/bunyan convention (`30` = info, `50` = error).

**Text lines.** A timestamp anywhere on the line in ISO-8601, `YYYY-MM-DD HH:MM:SS,mmm` or syslog
`Mon DD HH:MM:SS` form; a level token such as `INFO`, `[WRN]`, `error:`; trailing `key=value`
pairs are extracted into fields. Lines with neither, like stack-trace frames, are kept with an
unknown level rather than dropped, so `--grep` still finds them.

**Levels** are normalised across ecosystems: `Information`, `INF`, `info` and `30` are all `INFO`;
`CRITICAL`, `PANIC`, `FTL` are all `FATAL`.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The test suite covers the parsers against real-world line shapes, the filter predicates, the
aggregation maths, the CLI end to end on the files in [`examples/`](examples/), the SQLite store
(round-tripping parsed records and persisting alert rules), the pure analysis modules (facet
percentiles, alert evaluation, before/after compare, spike detection) and the web console via
`TestClient` (upload, filtering, facets, compare, alerts, export, the JSON API, errors). CI runs it
on Linux and Windows across Python 3.10 to 3.13.

## Project layout

```
src/logsift
├── cli.py        argument parsing, input streaming, output formatting, `serve`
├── parsers.py    JSON and text line parsing, timestamp normalisation
├── filters.py    FilterSpec -> predicate, duration and key=value parsing
├── stats.py      message templating and bucketed summaries
├── models.py     Level enum and the Record dataclass
├── facets.py     field value facets and numeric percentiles (pure)
├── alerts.py     saved alert rules and their evaluation (pure)
├── compare.py    before/after dataset diffing (pure)
├── insights.py   timeline spike detection (pure)
├── store.py      SQLite persistence for datasets and alert rules ([web])
├── web.py        FastAPI console + JSON API ([web])
└── templates/    the console's HTML (inline-styled, no asset pipeline)
tests/            pytest suite
examples/         sample JSON and text logs used by the tests and the README
```

## Ideas for later

- `--follow` / live tail in the console over a websocket
- Facets and percentiles from the CLI (`--count-by status`, `--pct ms`)
- Alert rules that run on a schedule and notify a webhook

## License

MIT
