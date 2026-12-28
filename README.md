# dci-report-gen

A YAML-driven report generation engine for [DCI](https://docs.distributed-ci.io/) (Distributed CI), Jira, and GitHub data. Define your report in a YAML config file with a Jinja2 template for layout, and the engine fetches data from the APIs and produces PDF or Markdown output.

## Installation

```bash
pip install -e ".[dev]"
```

Or with [uv](https://docs.astral.sh/uv/) (recommended):

```bash
uv sync --extra dev
```

### System dependencies (for PDF output)

WeasyPrint requires system libraries for PDF rendering.

On Fedora/RHEL:

```bash
dnf install pango cairo gdk-pixbuf2
```

On Debian/Ubuntu:

```bash
apt install libpango-1.0-0 libcairo2 libgdk-pixbuf-2.0-0
```

On macOS (Homebrew):

```bash
brew install pango cairo glib
```

Then add to your `.env` so WeasyPrint can find them:

```env
DYLD_LIBRARY_PATH=/opt/homebrew/lib
```

## Quick start

```bash
# Generate a Markdown report
dci-report-gen config.yaml -o report.md

# Generate a PDF report
dci-report-gen config.yaml -o report.pdf

# Override variables from the command line
dci-report-gen config.yaml -o report.md --var date_start=2025-06-01

# List predefined templates
dci-report-gen --list-templates
```

With uv:

```bash
uv run --extra dev dci-report-gen config.yaml -o report.md
```

## Authentication

Credentials are read from environment variables. Create a `.env` file in the project root (it is gitignored):

```env
# DCI (required for DCI data)
DCI_CS_URL=https://api.distributed-ci.io
DCI_CLIENT_ID=remoteci/<your-client-id>
DCI_API_SECRET=<your-api-secret>

# Jira (required for Jira data)
JIRA_URL=https://redhat.atlassian.net
JIRA_TOKEN=<your-jira-token>
JIRA_EMAIL=<your-email>          # required for Atlassian Cloud (uses basic_auth)

# GitHub (required for GitHub data)
GITHUB_TOKEN=<your-github-token>

# Google Sheets (required for google_sheet data; pip install 'dci-report-gen[sheets]')
GOOGLE_SHEETS_CREDENTIALS=/path/to/service-account.json   # or the JSON key itself

# macOS only — WeasyPrint PDF support
DYLD_LIBRARY_PATH=/opt/homebrew/lib
```

Only the credentials for data sources used in your config are required.

### Google Sheets service account setup

The `google_sheet` source authenticates as a Google Cloud **service account** with the read-only scope `https://www.googleapis.com/auth/spreadsheets.readonly`. No user OAuth flow is involved, so it works unattended in CI. One-time setup (Cloud Console or `gcloud`):

1. **Pick a Google Cloud project** you can administer, and enable the Google Sheets API on it:

   ```bash
   gcloud config set project <PROJECT_ID>
   gcloud services enable sheets.googleapis.com
   ```

2. **Create the service account.** It needs **no IAM role** on the project: access is granted per spreadsheet (step 4).

   ```bash
   gcloud iam service-accounts create sheets-reader \
     --display-name "dci-report-gen Google Sheets reader"
   ```

   Its email is `sheets-reader@<PROJECT_ID>.iam.gserviceaccount.com`.

3. **Create a JSON key** and store it outside the repository:

   ```bash
   gcloud iam service-accounts keys create ~/.config/dci-report-gen/sheets-reader.json \
     --iam-account sheets-reader@<PROJECT_ID>.iam.gserviceaccount.com
   chmod 600 ~/.config/dci-report-gen/sheets-reader.json
   ```

   If this fails with `FAILED_PRECONDITION` / `Key creation is not allowed`, the organization policy `iam.disableServiceAccountKeyCreation` (or `iam.managed.disableServiceAccountKeyCreation`) is enforced on that project: use another project or ask its administrators.

4. **Share each spreadsheet** with the service account email as **Viewer** (Share button in Google Sheets, untick "Notify people"). This is the only permission needed. Without it the API returns 403 and the report fails with an explicit message.

5. **Expose the key** through `GOOGLE_SHEETS_CREDENTIALS`, either as a path or as the JSON content itself:

   ```bash
   # Local run
   export GOOGLE_SHEETS_CREDENTIALS=~/.config/dci-report-gen/sheets-reader.json
   uv run --extra sheets dci-report-gen my-config.yaml -o /tmp/report.md
   ```

   - **GitLab CI**: add a *File* type variable `GOOGLE_SHEETS_CREDENTIALS` (protected, not masked since JSON cannot be masked) with the key content; GitLab exposes it as a file path.
   - **GitHub Actions**: store the key content in a repository secret and pass it as `GOOGLE_SHEETS_CREDENTIALS: ${{ secrets.GOOGLE_SHEETS_CREDENTIALS }}`.
   - Install the optional dependency where the report runs: `pip install 'dci-report-gen[sheets]'`.

Security notes: never commit the key (keep it out of the repo, `.env` is gitignored), use one service account per purpose, and rotate or delete keys you no longer need (`gcloud iam service-accounts keys list|delete --iam-account <SA_EMAIL>`).

| Error message | Likely cause |
|---------------|--------------|
| `HTTP 403 ... The caller does not have permission` | Spreadsheet not shared with the service account (step 4) |
| `HTTP 403 ... Google Sheets API has not been used in project ...` | Sheets API not enabled on the key's project (step 1) |
| `HTTP 404` | Wrong `spreadsheet_id` |
| `HTTP 400` | Malformed A1 range or unknown tab name |
| `google_sheet: no value in ...` | Empty range (rows moved?); set `allow_empty: true` if expected |
| `google_sheet source requires google-auth` | Missing optional dependency: install the `sheets` extra |
| `google_sheet source requires GOOGLE_SHEETS_CREDENTIALS` | Variable not set in the environment / CI |

## Config file format

A config file defines the report metadata, named data sources, variables, and a Jinja2 layout template.

```yaml
report:
  title: "Weekly CI Report"
  author: "DCI Team"
  date: auto
  layout: weekly-report.md.j2

vars:
  date_start: "2025-06-01"

data:
  daily_jobs:
    type: dci
    query: "(((tags in ['daily']) and (components.type='ocp')) and (created_at>='{{date_start}}'))"
    fields: ["id", "name", "status", "created_at", "duration"]
    limit: 20
    sort: "-created_at"
  open_tickets:
    type: jira
    jql: "project = CILAB AND status = Open"
    max_results: 50
```

The engine fetches all named data sources, then passes them as context variables to the Jinja2 template.

Var values can use relative date expressions: `{today}` and a weekday name, `{monday}` … `{sunday}` (the most recent such day, today included: `{monday}` is the Monday of the current ISO week, `{thursday}` is today on a Thursday and the previous Thursday otherwise), each with an optional day offset such as `{today-7d}` or `{thursday-91d}`. Vars can reference other vars (`{{days}}`, `{{days*2}}`) and be overridden on the command line with `--var key=value`.

### Data sources

Each entry in the `data` block defines a named data source.

**DCI** (`type: dci`) — searches DCI jobs via the analytics API:

| Field             | Description                                       | Default       |
|-------------------|---------------------------------------------------|---------------|
| `query`           | DCI search query (parenthesized DSL)              | required      |
| `fields`          | List of fields to return                          | all           |
| `limit`           | Max number of results                             | `100`         |
| `sort`            | Sort field (prefix `-` for desc)                  | `-created_at` |
| `aggs`            | Elasticsearch aggregation object                  | none          |
| `include_results` | Include test result counts (`results`, `tests`)   | `false`       |
| `include_files`   | Download job file contents                        | `false`       |
| `file_patterns`   | List of regex patterns to filter files            | all           |

**Jira** (`type: jira`) — runs a JQL query:

| Field         | Description                  | Default                                    |
|---------------|------------------------------|--------------------------------------------|
| `jql`         | JQL query string             | required                                   |
| `max_results` | Max number of results        | `50`                                       |
| `fields`      | List of fields to extract    | `key`, `summary`, `status`, `assignee`     |

**GitHub** (`type: github`) — searches issues and pull requests:

| Field         | Description               | Default                                    |
|---------------|---------------------------|--------------------------------------------|
| `query`       | GitHub search query       | required                                   |
| `max_results` | Max number of results     | `50`                                       |
| `fields`      | List of fields to extract | `number`, `title`, `state`, `author`       |

**PR ↔ Jira Audit** (`type: pr_jira_audit`) — cross-references GitHub PRs with Jira tickets:

| Field         | Description                                           | Default  |
|---------------|-------------------------------------------------------|----------|
| `query`       | GitHub search query for PRs                           | required |
| `max_results` | Max number of PRs to fetch                            | `200`    |
| `params.jira_projects` | Comma-separated Jira project keys to search  | required |

For each PR, the fetcher searches Jira for tickets referencing the PR URL (in description, comments, or web links) using exact-phrase JQL matching. Returns a list of dicts with `number`, `title`, `url`, `repo`, `author`, `created_at`, `linked` (bool), and `jira_keys` (list).

**Jira Backlog Trend** (`type: jira_backlog_trend`) — reconstructs the open-backlog count at a series of past dates for trend charting:

| Field                 | Description                                               | Default  |
|-----------------------|-----------------------------------------------------------|----------|
| `params.base_jql`     | Base JQL scope, e.g. `project = CILAB`                    | required |
| `params.start_date`   | First sample date, `YYYY-MM-DD`                           | required |
| `params.end_date`     | Last sample date, `YYYY-MM-DD`                            | today    |
| `params.granularity`  | Sampling step: `daily`, `weekly`, or `monthly`           | `weekly` |

For each sampled date `D`, a ticket counts as **open** when it was created on or before `D` and not yet resolved by `D` (`created <= D AND (resolutiondate is EMPTY OR resolutiondate > D)`). It additionally counts as **active** when it is assigned (`assignee is not EMPTY`) — a count-based approximation using the *current* assignee state. The **ratio** is `active / open`, i.e. the share of the open backlog being worked on. Alongside these point-in-time **stock** counts, each row also carries the per-period **flow** counts over the interval since the previous sample: **created** (`created > prev AND created <= D`) and **closed** (`resolutiondate > prev AND resolutiondate <= D`); both are `0` for the first sample. The stock-flow identity holds: `open[i] - open[i-1] == created[i] - closed[i]`. Counts use Jira's lightweight `approximate-count` endpoint (no issue payloads), so the fetcher is cheap even over long ranges. Returns a list of dicts `{"date": "YYYY-MM-DD", "open": <int>, "active": <int>, "ratio": <float>, "created": <int>, "closed": <int>}` sorted ascending by date. Pair it with the `trend_chart_svg` Jinja filter to render inline SVG line charts (see `examples/jira-backlog-trend.md.j2`), overlaying multiple series — e.g. open vs active for the stock, and created vs closed for the flow.

Scope is purely driven by `base_jql`, so the same config serves any project, team label, or issue type. For a **bug-only** backlog & flow, override `base_jql` with `AND issuetype = Bug` (and set `scope=Bugs` for the header) — no separate config needed.

**Google Sheet** (`type: google_sheet`) — reads cells from a spreadsheet with a service account (needs the `sheets` extra and `GOOGLE_SHEETS_CREDENTIALS`; share the sheet with the service account email, see [Google Sheets service account setup](#google-sheets-service-account-setup)):

| Field                  | Description                                                        | Default             |
|------------------------|--------------------------------------------------------------------|---------------------|
| `params.spreadsheet_id`| Spreadsheet ID (from its URL)                                      | required            |
| `params.ranges`        | List of A1 ranges, e.g. `["'Summary'!C26", "Data!A1:D20"]`         | required            |
| `params.header`        | Read each range as a table: first row = column names               | `false`             |
| `params.allow_empty`   | Accept ranges without any value (otherwise the report fails)       | `false`             |
| `params.value_render`  | `UNFORMATTED_VALUE`, `FORMATTED_VALUE` or `FORMULA`                | `UNFORMATTED_VALUE` |

By default it returns one row per range, in request order: `{"range", "resolved_range", "value" (top-left cell), "cells" (list of rows)}`, so a template can use `{{ pass_rate[0].value }}` or `{{ pass_rate[0].cells[0][2] }}`. With `header: true`, the first non-blank row of each range gives the column names (empty header cells become `colN`), blank rows are skipped, and each other row becomes a dict keyed by the header cells, plus `_range`. Unformatted values keep numeric cells as numbers (a number formatted as `74.6%` returns `0.746`; a cell holding the text `74.6%` stays a string). HTTP errors (403 sheet not shared, 404 wrong ID, 400 bad range) and empty ranges fail the report with an explicit message instead of rendering blank values.

**Optional sources** — by default, a source that fails (API error, auth failure, timeout…) aborts the whole report. Add `optional: true` to a source that only enriches the report, so a failure degrades gracefully instead:

```yaml
data:
  ticket_status:
    type: jira
    jql: "key in ({{keys:tickets}})"
    optional: true   # Jira down or bad credentials -> report still rendered
```

A failed optional source logs a warning and yields no rows. Its error message is exposed in the `source_errors` template variable (a dict keyed by source name), so the template can tell "no data" from "fetch failed":

```jinja
{% if source_errors.ticket_status %}_Jira status unavailable._{% endif %}
```

Config errors (e.g. an unknown source `type`) still fail the report. Note that some APIs report bad credentials as an empty result rather than an error (Jira `/search/jql` returns `200` with no issues): this is not detected as a failure.

### Variables

The `vars` block defines variables substituted into data source queries using `{{var_name}}` syntax. Variables can be overridden from the CLI with `--var KEY=VALUE`.

## Jinja2 layout templates

The `layout` field in the config points to a Jinja2 template file (`.md.j2`). The template receives all fetched data sources as variables, plus `title`, `author`, `date`, and any `vars`.

Templates are searched in this order:
1. The directory containing the YAML config file
2. The built-in templates directory (`src/dci_report_gen/templates/`)

### Example template (`weekly-report.md.j2`)

```jinja
# {{ title }}

**Author:** {{ author }}
**Date:** {{ date }}

## Recent OCP Daily Jobs

| Name | Status | Date | Duration | Link |
| ---- | ------ | ---- | -------- | ---- |
{% for job in daily_jobs %}
| {{ job.name }} | {{ job.status }} | {{ job.created_at | date }} | {{ job.duration | duration }} | [View](https://www.distributed-ci.io/jobs/{{ job.id }}) |
{% endfor %}
```

### Custom filters

| Filter               | Description                                               | Example                                    |
|----------------------|-----------------------------------------------------------|--------------------------------------------|
| `duration`           | Seconds → `Xh Ym Zs`                                     | `{{ job.duration \| duration }}`           |
| `compact_duration`   | Seconds → `1h09m` or `48m40s` (compact, no seconds for ≥1h) | `{{ job.duration \| compact_duration }}` |
| `human_duration`     | Seconds → `Xm YYs` (or long form)                        | `{{ job.duration \| human_duration }}`     |
| `date`               | ISO timestamp → `YYYY-MM-DD HH:MM`                        | `{{ job.created_at \| date }}`             |
| `jira_link`          | Jira key → Markdown link                                  | `{{ key \| jira_link }}`                   |
| `github_link`        | PR number → Markdown link                                 | `{{ pr \| github_link(repo) }}`            |
| `dci_link`           | DCI job ID → short linked ID                              | `{{ job.id \| dci_link }}`                 |
| `short_id`           | Truncate a UUID to N chars (default 8)                    | `{{ job.id \| short_id }}`                 |
| `status_emoji`       | DCI/test status → emoji (✅ ❌ 🔄)                         | `{{ job.status \| status_emoji }}`         |
| `find_testcase`      | Find a testcase by name in a tests list                   | `{{ job.tests \| find_testcase('hwlat') }}`|
| `find_file`          | Find file content by regex pattern                        | `{{ job.files \| find_file('timing') }}`   |
| `regex_extract`      | Extract first capture group from text                     | `{{ text \| regex_extract('Version: (.+)')}}` |
| `yaml_path`          | Parse YAML text and extract a dotted key path             | `{{ text \| yaml_path('spec.version') }}`  |
| `github_run_link`    | Find GitHub Actions run link from job tags                | `{{ job.tags \| github_run_link(repo) }}`  |
| `trend_chart_svg`    | Rows `[{date, open}]` → inline SVG line chart (one or more series via `series=[...]`) | `{{ backlog \| trend_chart_svg(title="Backlog", series=[{"key":"open","label":"Open"},{"key":"active","label":"Active"}]) }}` |

## Examples

### Weekly OCP daily jobs report

Fetches DCI jobs tagged `daily` for OCP components:

```bash
dci-report-gen examples/weekly-report.yaml -o report.md
dci-report-gen examples/weekly-report.yaml -o report.pdf
```

### PR ↔ Jira traceability audit

Finds all open PRs for a given GitHub user and checks which ones have a corresponding Jira ticket:

```bash
dci-report-gen examples/pr-jira-audit.yaml -o audit.md --var github_username=fredericlepied
```

### Jira open-backlog trend

Reconstructs the open-ticket count (stock) plus per-period created/closed (flow) at each sampled date and renders two trend charts. Defaults to CILAB, all issue types, weekly, from `2026-04-06` to today:

```bash
dci-report-gen examples/jira-backlog-trend.yaml -o backlog.md
dci-report-gen examples/jira-backlog-trend.yaml -o backlog.pdf

# Other project / range / granularity:
dci-report-gen examples/jira-backlog-trend.yaml -o backlog.pdf \
  --var project=CNF --var start_date=2026-01-01 --var granularity=monthly

# Bug-only scope (same config, just narrow base_jql + set scope label):
dci-report-gen examples/jira-backlog-trend.yaml -o cilab-bugs.pdf \
  --var 'base_jql=project = CILAB AND issuetype = Bug' \
  --var scope=Bugs --var 'title=CILAB Bug Backlog & Flow Trend'

# Team-filtered bugs (narrow the scope with a label):
dci-report-gen examples/jira-backlog-trend.yaml -o team-bugs.pdf \
  --var 'base_jql=project = ABC AND issuetype = Bug AND labels = team-triage' \
  --var scope=Bugs --var 'title=Team Bug Backlog & Flow Trend'
```

### Ticket priority (failing daily jobs)

Ranks the Jira tickets referenced in failing/error **daily** DCI job comments by a priority score combining how many days a ticket was seen, how many jobs it affected, and how many labs it spans. A native ElasticSearch aggregation (`by_comment` → `by_day` + nested `by_lab`) does the counting server-side; a second Jira source enriches each ranked id (summary/status/assignee/created) via a template-side join. Tickets marked Done/Closed/Resolved that still appear are flagged as possible regressions. Defaults to CILAB over the last 14 days:

```bash
dci-report-gen examples/ticket-priority.yaml -o ticket-priority.md

# Other project / window (project drives both the id regex and the Jira JQL):
dci-report-gen examples/ticket-priority.yaml -o ticket-priority.md \
  --var project=CNF --var lookback_days=30
```

### Partner weekly snapshot

One-page weekly summary of a DCI partner team for management: weather status (🟢 ≥ 80% / 🟡 ≥ 50% / 🔴 job success rate), KPIs vs the 12-week average, remoteci × topic scope with main OCP version and last success, test statistics with top failing testcases, a 13-week stacked bar chart and points of attention (failing jobs, failure reasons, at-risk topics). All counting is done server-side with ElasticSearch aggregations. By default the reporting week is the last complete ISO week (Mon → Sun), whatever the day the report runs:

```bash
dci-report-gen examples/partner-snapshot.yaml -o snapshot.pdf \
  --var team=demo-team --var "partner=Demo Team" \
  --var journal_url=https://docs.google.com/document/d/...

# Another week:
dci-report-gen examples/partner-snapshot.yaml -o snapshot.pdf --var team=demo-team \
  --var date_end=2026-11-16 --var week_start=2026-11-09 --var trend_start=2026-08-17

# Thursday → Thursday weeks (e.g. for a Thursday afternoon review meeting):
dci-report-gen examples/partner-snapshot.yaml -o snapshot.md --var team=demo-team \
  --var anchor=thursday --var week_offset=0d
```

`anchor` sets the weekday the weeks start and end on (00:00 UTC, end excluded); `week_offset` aligns the 7-day trend buckets on it (`monday +4d`, `tuesday +5d`, `wednesday +6d`, `thursday 0d`, `friday +1d`, `saturday +2d`, `sunday +3d`). A warning is shown in the report if both do not match. Weeks are labelled by date range (e.g. `05/11→12/11`).

Rates with nothing to divide by are shown as `n/a`, topics without any finished job as `—`, and volume variations are flagged as not significant when the baseline averages fewer than `min_jobs` (default 5) jobs per week.

### Closed tickets still referenced in DCI

Lists Jira tickets that are closed but still referenced by DCI jobs during the period: workaround tickets tagged on jobs with the `workarounds` key/value ≥ 1, and bugs referenced by a testcase `<property name="ticket">`. Two DCI aggregations collect the keys (any Jira project), then two Jira sources keep only `statusCategory = Done`. Defaults to the last 30 days:

```bash
dci-report-gen examples/closed-tickets-in-dci.yaml -o closed-tickets.md

dci-report-gen examples/closed-tickets-in-dci.yaml -o closed-tickets.md \
  --var date_start=2026-10-01 --var date_end=2026-10-31
```

### Failed testcase ticket coverage

Measures how many failed testcase runs are "under control", i.e. carry a `ticket` testcase property added to the JUnit results by the CI pipeline's post-processing step, and lists the most frequent failures without one as candidates for new rules. Everything is computed with nested ElasticSearch aggregations over all failure/error jobs of a team in the window: ratios A/B/C, a weekly trend of the headline ratio, the ticketed failures grouped by ticket, and the top unticketed testcases. Defaults to the last 30 days:

```bash
dci-report-gen examples/testcase-ticket-coverage.yaml -o ticket-coverage.md \
  --var 'team=<DCI team name>'

# Last seven days, with lab prefixes stripped from site names:
dci-report-gen examples/testcase-ticket-coverage.yaml -o ticket-coverage.md \
  --var 'team=<DCI team name>' --var lookback_days=7 --var site_prefix=lab-
```

`team` has no default and must be provided. Only jobs with status `failure`/`error` are counted: failed testcases inside `success` jobs are non-blocking and excluded. The report is only meaningful for teams whose JUnit files go through a step that sets the `ticket` property. By default it only looks at jobs tagged `daily`; override with `--var "tags_filter= and (tags in ['nightly'])"` or disable the tag filter with `--var tags_filter=`. Testcase names link to the DCI analytics job-stats view for that exact test, team and window.

### Using a predefined template

```yaml
template:
  type: daily-status
  params:
    date_start: "2025-06-01"
    limit: 10
```

```bash
dci-report-gen examples/use-template.yaml -o report.md
```

## Predefined templates

| Name                    | Description                                      |
|-------------------------|--------------------------------------------------|
| `daily-status`          | Daily CI job status report                       |

List available templates:

```bash
dci-report-gen --list-templates
```

### Writing a custom template

Place a YAML file in `src/dci_report_gen/templates/` alongside its `.md.j2` layout:

```yaml
description: "My custom report"

params:
  date_start:
    required: true
  limit:
    default: 50

report:
  title: "My Report — {{ date_start }}"
  layout: my-report.md.j2

data:
  jobs:
    type: dci
    query: "..."
    limit: "{{limit}}"
```

## Output formats

| Extension | Output                                              |
|-----------|-----------------------------------------------------|
| `.md`     | Markdown rendered by Jinja2                         |
| `.pdf`    | Markdown → HTML → PDF via WeasyPrint + CSS styling  |

## Legacy sections mode

For simple reports without a Jinja2 template, use the `sections` format:

```yaml
report:
  title: "Simple Report"

sections:
  - name: "OCP Jobs"
    source:
      type: dci
      query: "..."
      fields: ["id", "status"]
    render:
      style: table
      columns:
        - header: "Job ID"
          field: "id"
        - header: "Status"
          field: "status"
```

Supported render styles: `table`, `list`, `summary`, `count`.

## Project structure

```
src/dci_report_gen/
├── cli.py              # CLI entry point
├── config.py           # YAML config loading and dataclasses
├── engine.py           # Fetch → render pipeline
├── fetchers/
│   ├── dci.py          # DCI job search (dciclient)
│   ├── jira.py         # Jira JQL queries
│   ├── github.py       # GitHub issue/PR search
│   ├── pr_jira_audit.py # PR ↔ Jira cross-reference audit
│   └── jira_backlog_trend.py # Point-in-time open-backlog trend
├── renderers/
│   ├── jinja.py        # Jinja2 rendering + custom filters
│   ├── markdown.py     # Markdown renderer (legacy sections mode)
│   ├── pdf.py          # PDF renderer (legacy sections mode)
│   ├── formatters.py   # Shared value formatting (date, duration)
│   └── default.css     # PDF stylesheet
└── templates/
    ├── registry.py               # Template discovery and expansion
    ├── daily-status.yaml
    └── daily-status.md.j2

examples/
├── weekly-report.yaml            # OCP daily jobs example
├── weekly-report.md.j2
├── pr-jira-audit.yaml            # PR ↔ Jira traceability audit
├── pr-jira-audit.md.j2
├── jira-backlog-trend.yaml       # Jira open-backlog stock/flow trend
├── jira-backlog-trend.md.j2
├── ticket-priority.yaml          # Rank tickets by failing-daily-job footprint
├── ticket-priority.md.j2
├── partner-snapshot.yaml         # One-page weekly snapshot of a partner team
├── partner-snapshot.md.j2
├── testcase-ticket-coverage.yaml # Failed testcase ticket coverage
├── testcase-ticket-coverage.md.j2
└── use-template.yaml             # Predefined template usage
```

## Development

```bash
uv sync --extra dev
uv run --extra dev pytest
uv run --extra dev ruff check src/ tests/
```

## License

Apache License 2.0
