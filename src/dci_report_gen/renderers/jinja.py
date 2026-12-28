from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote_plus

import markdown as md
import yaml
from jinja2 import Environment, FileSystemLoader

from dci_report_gen.renderers.formatters import _format_date, _format_duration

DEFAULT_CSS = Path(__file__).parent / "default.css"
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"


def _build_env(search_paths: list[str | Path]) -> Environment:
    env = Environment(
        loader=FileSystemLoader([str(p) for p in search_paths]),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["duration"] = _filter_duration
    env.filters["date"] = _filter_date
    env.filters["jira_link"] = _filter_jira_link
    env.filters["github_link"] = _filter_github_link
    env.filters["status_emoji"] = _filter_status_emoji
    env.filters["dci_link"] = _filter_dci_link
    env.filters["short_id"] = _filter_short_id
    env.filters["human_duration"] = _filter_human_duration
    env.filters["compact_duration"] = _filter_compact_duration
    env.filters["find_testcase"] = _filter_find_testcase
    env.filters["github_run_link"] = _filter_github_run_link
    env.filters["find_file"] = _filter_find_file
    env.filters["regex_extract"] = _filter_regex_extract
    env.filters["md_cell"] = _filter_md_cell
    env.filters["dci_job_stats_link"] = _filter_dci_job_stats_link
    env.filters["dci_testcase_link"] = _filter_dci_testcase_link
    env.filters["yaml_path"] = _filter_yaml_path
    env.filters["line_chart_svg"] = _filter_line_chart_svg
    env.filters["trend_chart_svg"] = _filter_trend_chart_svg
    env.filters["grouped_bar_chart_svg"] = _filter_grouped_bar_chart_svg
    env.filters["stacked_bar_chart_svg"] = _filter_stacked_bar_chart_svg
    env.filters["sparkline"] = _filter_sparkline
    env.filters["iso_week"] = _filter_iso_week
    env.filters["add_days"] = _filter_add_days
    return env


def _filter_duration(value):
    if value is None:
        return ""
    return _format_duration(value)


def _filter_date(value):
    if value is None:
        return ""
    return _format_date(value)


def _filter_jira_link(key, base_url="https://redhat.atlassian.net"):
    if not key:
        return ""
    return f"[{key}]({base_url}/browse/{key})"


def _filter_github_link(number, repo=""):
    if not number:
        return ""
    if repo:
        return f"[#{number}](https://github.com/{repo}/pull/{number})"
    return f"#{number}"


_STATUS_EMOJI = {
    "success": "✅",
    "failure": "❌",
    "error": "❌",
    "killed": "❌",
    "running": "\U0001f504",
    "new": "\U0001f504",
    "pre-run": "\U0001f504",
    "post-run": "\U0001f504",
}


def _filter_status_emoji(value):
    return _STATUS_EMOJI.get(str(value), str(value))


def _filter_dci_link(job_id, tab="tests"):
    if not job_id:
        return ""
    short = str(job_id)[:8]
    return f"[{short}](https://www.distributed-ci.io/jobs/{job_id}/{tab})"


def _filter_short_id(value, length=8):
    if not value:
        return ""
    return str(value)[:length]


def _filter_compact_duration(seconds):
    try:
        s = int(float(seconds))
    except (ValueError, TypeError):
        return str(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m"
    return f"{m}m{sec:02d}s"


def _filter_human_duration(seconds, style="short"):
    try:
        s = int(float(seconds))
    except (ValueError, TypeError):
        return str(seconds)
    m, sec = divmod(s, 60)
    if style == "long":
        return f"{m} minutes and {sec} seconds"
    return f"{m}m {sec:02d}s"


def _filter_find_testcase(tests, name):
    if not tests:
        return None
    for test in tests:
        for suite in test.get("testsuites", []):
            for tc in suite.get("testcases", []):
                if name in tc.get("name", ""):
                    return tc
    return None


def _filter_github_run_link(tags, repo):
    if not tags or not repo:
        return ""
    for tag in tags:
        tag_str = str(tag)
        if tag_str.startswith("github-"):
            run_id = tag_str[len("github-"):]
            return f"[{tag_str}](https://github.com/{repo}/actions/runs/{run_id})"
    return ""


def _filter_find_file(files, pattern):
    if not files:
        return None
    for f in files:
        if re.search(pattern, f.get("name", "")):
            return f.get("content")
    return None


def _filter_md_cell(value):
    """Escape a value for safe use inside a Markdown table cell.

    Pipes would otherwise end the cell; newlines would break the row.
    """
    if value is None:
        return ""
    text = str(value)
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    text = re.sub(r"\s*[\r\n]+\s*", " ", text)
    return text


def _filter_dci_job_stats_link(
    comment, after, before, base_url="https://www.distributed-ci.io"
):
    """Build a DCI analytics job_stats URL filtering by comment and date range."""
    query = quote_plus(f"(comment = '{comment}')")
    return (
        f"{base_url}/analytics/job_stats?query={query}"
        f"&range=custom&after={after}&before={before}&limit=200&offset=0"
        f"&groupByKey=topic&sliceByKey=name"
    )


def _filter_dci_testcase_link(
    name, team, after, before, base_url="https://www.distributed-ci.io"
):
    """Build a DCI analytics job_stats URL for one exact testcase of a team.

    The query already pins the testcase name, so the view groups bars by job
    name (groupByKey=name) and slices them by topic (sliceByKey=topic).
    """
    if not name:
        return ""

    def _esc(value):
        return str(value).replace("\\", "\\\\").replace("'", "\\'")

    query = (
        f"(tests.testsuites.testcases.name = '{_esc(name)}')"
        f" and (team.name = '{_esc(team)}')"
    )
    return (
        f"{base_url}/analytics/job_stats?query={quote_plus(query)}"
        f"&range=custom&after={after}&before={before}&limit=200&offset=0"
        f"&groupByKey=name&sliceByKey=topic"
    )


def _filter_regex_extract(text, pattern):
    if not text:
        return None
    m = re.search(pattern, str(text))
    if m:
        g = m.group(1)
        return g.strip() if g is not None else None
    return None


def _filter_yaml_path(text, dotted_path):
    if not text:
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    for key in dotted_path.split("."):
        if isinstance(data, dict):
            data = data.get(key)
        else:
            return None
    return data


def _filter_line_chart_svg(
    buckets: list[dict],
    title: str = "Jobs with *console.log (%)",
) -> str:
    """Generate a responsive inline SVG multi-line chart from ES bucket data.

    Uses viewBox + width="100%" so the chart scales to fit any container.
    Legend is rendered below the plot area to avoid horizontal overflow.

    Each bucket must have:
      - bucket.rc_name.hits.hits[0]._source.remoteci.name: display name
      - bucket.by_week.buckets[]: {key_as_string, doc_count, with_console_log.doc_count}
    """
    import html as _html
    import math

    if not buckets:
        return ""

    # --- unique weeks, sorted ascending ---
    weeks_set: set[str] = set()
    for b in buckets:
        for w in b.get("by_week", {}).get("buckets", []):
            weeks_set.add(w["key_as_string"][:10])
    weeks = sorted(weeks_set)
    if not weeks:
        return ""

    # --- 22 distinguishable colours + 3 dash patterns as CVD secondary encoding ---
    _BASE_COLORS = [
        "#2a78d6", "#eb6834", "#1baf7a", "#eda100",
        "#e87ba4", "#008300", "#4a3aa7", "#e34948",
    ]
    _EXTRA_COLORS = [
        "hsl(195,65%,35%)", "hsl(30,70%,38%)", "hsl(155,60%,32%)", "hsl(55,75%,35%)",
        "hsl(320,60%,42%)", "hsl(100,55%,32%)", "hsl(265,55%,48%)", "hsl(10,65%,42%)",
        "hsl(230,50%,50%)", "hsl(75,60%,35%)", "hsl(180,65%,30%)", "hsl(15,65%,45%)",
        "hsl(280,50%,40%)", "hsl(45,70%,38%)",
    ]
    _ALL_COLORS = _BASE_COLORS + _EXTRA_COLORS
    _DASHES = ["none", "6,3", "4,2,1,2"]

    series = []
    for i, b in enumerate(buckets):
        hits = (b.get("rc_name", {}).get("hits", {}).get("hits", []) or [{}])
        name = (
            (hits[0] if hits else {})
            .get("_source", {})
            .get("remoteci", {})
            .get("name", b.get("key", f"rc-{i}"))
        )
        week_pct: dict[str, float] = {}
        for w in b.get("by_week", {}).get("buckets", []):
            week = w["key_as_string"][:10]
            total = w.get("doc_count", 0)
            with_log = w.get("with_console_log", {}).get("doc_count", 0)
            week_pct[week] = round(with_log / total * 100, 1) if total > 0 else 0.0
        series.append({
            "name": name,
            "data": week_pct,
            "color": _ALL_COLORS[i % len(_ALL_COLORS)],
            "dash": _DASHES[(i // len(_ALL_COLORS)) % len(_DASHES)],
        })

    # --- layout (internal viewBox coordinates) ---
    VW = 680          # viewBox width — scales to container via width="100%"
    L, T, B = 52, 36, 268        # plot left edge, top, bottom
    R = VW - 12                  # plot right edge
    pw, ph = R - L, B - T

    # Legend below the plot: 2 columns
    per_col = math.ceil(len(series) / 2)
    leg_row_h = 18
    leg_top = B + 52             # below x-axis labels (allow ~50px for rotated labels)
    col0_x, col1_x = L, L + (VW - L) // 2
    VH = leg_top + per_col * leg_row_h + 12

    SURFACE = "#fcfcfb"
    GRID = "#e1e0d9"
    AXIS_CLR = "#c3c2b7"
    MUTED = "#898781"
    TEXT = "#52514e"

    def xp(i: int) -> int:
        return L + round(i * pw / max(len(weeks) - 1, 1))

    def yp(pct: float) -> int:
        return B - round(pct / 100 * ph)

    out: list[str] = []
    # Responsive SVG: scales to container width, preserves aspect ratio
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {VW} {VH}" width="100%" '
        f'style="display:block;font-family:system-ui,sans-serif;'
        f'font-size:10px;background:{SURFACE}">'
    )

    # title
    out.append(
        f'<text x="{(L + R) // 2}" y="22" text-anchor="middle" '
        f'font-size="12" font-weight="600" fill="{TEXT}">'
        f'{_html.escape(title)}</text>'
    )

    # Y-axis grid + labels
    for pct in (0, 25, 50, 75, 100):
        y = yp(pct)
        out.append(f'<line x1="{L}" y1="{y}" x2="{R}" y2="{y}" stroke="{GRID}" stroke-width="1"/>')
        out.append(
            f'<text x="{L - 5}" y="{y + 4}" text-anchor="end" '
            f'fill="{MUTED}" font-variant-numeric="tabular-nums">{pct}%</text>'
        )

    # X-axis: vertical grid + rotated labels
    for i, week in enumerate(weeks):
        x = xp(i)
        out.append(f'<line x1="{x}" y1="{T}" x2="{x}" y2="{B}" stroke="{GRID}" stroke-width="1"/>')
        out.append(
            f'<text x="{x}" y="{B + 14}" text-anchor="end" fill="{MUTED}" '
            f'transform="rotate(-35,{x},{B + 14})">{week}</text>'
        )

    # plot border
    out.append(f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" stroke="{AXIS_CLR}" stroke-width="1"/>')

    # data lines (back-to-front: first series on top)
    for s in reversed(series):
        pts = [(xp(i), yp(s["data"][w])) for i, w in enumerate(weeks) if w in s["data"]]
        if len(pts) >= 2:
            pts_str = " ".join(f"{x},{y}" for x, y in pts)
            da = f'stroke-dasharray="{s["dash"]}"' if s["dash"] != "none" else ""
            out.append(
                f'<polyline points="{pts_str}" fill="none" stroke="{s["color"]}" '
                f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round" {da}/>'
            )
        for x, y in pts:
            # 2px surface ring then filled marker
            out.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{SURFACE}" stroke="{SURFACE}" stroke-width="2"/>')
            out.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{s["color"]}"/>')

    # legend — 2 columns below the plot
    for i, s in enumerate(series):
        col = i // per_col
        row = i % per_col
        lx = col0_x if col == 0 else col1_x
        ly = leg_top + row * leg_row_h
        da = f'stroke-dasharray="{s["dash"]}"' if s["dash"] != "none" else ""
        out.append(
            f'<line x1="{lx}" y1="{ly + 6}" x2="{lx + 18}" y2="{ly + 6}" '
            f'stroke="{s["color"]}" stroke-width="2" {da}/>'
        )
        out.append(f'<circle cx="{lx + 9}" cy="{ly + 6}" r="3" fill="{s["color"]}"/>')
        out.append(
            f'<text x="{lx + 22}" y="{ly + 10}" fill="{TEXT}" font-size="9.5">'
            f'{_html.escape(s["name"])}</text>'
        )

    out.append("</svg>")
    return "\n".join(out)


def _filter_grouped_bar_chart_svg(
    rows: list[dict],
    title: str = "",
    series: list[dict] | None = None,
) -> str:
    """Generate a responsive inline SVG grouped (multiple) bar chart.

    Expects ``rows`` as an ascending-ordered list of dicts, each with a
    ``label`` (x-axis category, e.g. "WK-1") and one numeric value per series
    key, e.g.::

        rows = [
            {"label": "WK-1", "total": 120, "pass": 110, "fail": 5,
             "skip": 3, "notrun": 2},
            ...
        ]

    ``series`` controls which bars are drawn, their order, label and colour.
    Defaults to the 5 test-outcome series (total / pass / fail / skip / not
    run). Y-axis auto-scales from 0 to a padded maximum. One group of bars is
    drawn per row; a legend is rendered below the plot.
    """
    import html as _html

    if not rows:
        return ""

    if series is None:
        series = [
            {"key": "total", "label": "Total", "color": "#2a78d6"},
            {"key": "pass", "label": "Pass", "color": "#1baf7a"},
            {"key": "fail", "label": "Fail", "color": "#e34948"},
            {"key": "skip", "label": "Skip", "color": "#eda100"},
            {"key": "notrun", "label": "Not run", "color": "#898781"},
        ]

    # --- max value for Y scale ---
    vmax = 0
    for r in rows:
        for s in series:
            try:
                vmax = max(vmax, int(r.get(s["key"], 0) or 0))
            except (TypeError, ValueError):
                pass
    if vmax <= 0:
        vmax = 1
    # pad to a "nice" rounded top
    import math

    step = 10 ** max(0, len(str(int(vmax))) - 2)
    ymax = int(math.ceil(vmax / step) * step) if step else vmax
    if ymax <= 0:
        ymax = vmax

    # --- layout (internal viewBox coordinates) ---
    VW = 680
    L, T, B = 52, 36, 268
    R = VW - 12
    pw, ph = R - L, B - T

    n_groups = len(rows)
    n_series = len(series)
    # group width with 18% outer padding between groups
    group_w = pw / max(n_groups, 1)
    inner_pad = group_w * 0.18
    bar_area = group_w - inner_pad
    bar_w = bar_area / max(n_series, 1)

    leg_row_h = 18
    leg_top = B + 52
    per_col = math.ceil(n_series / 3)  # up to 3 columns
    n_cols = min(n_series, 3)
    VH = leg_top + per_col * leg_row_h + 12

    SURFACE = "#fcfcfb"
    GRID = "#e1e0d9"
    AXIS_CLR = "#c3c2b7"
    MUTED = "#898781"
    TEXT = "#52514e"

    def yp(v: float) -> float:
        return B - (v / ymax * ph)

    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {VW} {VH}" width="100%" '
        f'style="display:block;font-family:system-ui,sans-serif;'
        f'font-size:10px;background:{SURFACE}">'
    )

    if title:
        out.append(
            f'<text x="{(L + R) // 2}" y="22" text-anchor="middle" '
            f'font-size="12" font-weight="600" fill="{TEXT}">'
            f'{_html.escape(title)}</text>'
        )

    # Y-axis grid + labels (5 ticks)
    for i in range(5):
        v = ymax * i / 4
        y = yp(v)
        out.append(
            f'<line x1="{L}" y1="{y:.1f}" x2="{R}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{L - 5}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="{MUTED}" font-variant-numeric="tabular-nums">'
            f'{int(round(v))}</text>'
        )

    # plot border
    out.append(
        f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" '
        f'stroke="{AXIS_CLR}" stroke-width="1"/>'
    )

    # bars + x labels
    for gi, r in enumerate(rows):
        gx = L + gi * group_w + inner_pad / 2
        for si, s in enumerate(series):
            try:
                val = int(r.get(s["key"], 0) or 0)
            except (TypeError, ValueError):
                val = 0
            bx = gx + si * bar_w
            by = yp(val)
            bh = B - by
            out.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(bar_w - 1, 0.5):.1f}" '
                f'height="{bh:.1f}" fill="{s["color"]}"/>'
            )
        # x-axis label (category) centred under the group
        cx = gx + bar_area / 2
        out.append(
            f'<text x="{cx:.1f}" y="{B + 14}" text-anchor="end" fill="{MUTED}" '
            f'transform="rotate(-35,{cx:.1f},{B + 14})">'
            f'{_html.escape(str(r.get("label", gi)))}</text>'
        )

    # legend — up to 3 columns below the plot
    col_w = (VW - L) // n_cols if n_cols else (VW - L)
    for i, s in enumerate(series):
        col = i // per_col
        row = i % per_col
        lx = L + col * col_w
        ly = leg_top + row * leg_row_h
        out.append(
            f'<rect x="{lx}" y="{ly}" width="12" height="12" fill="{s["color"]}"/>'
        )
        out.append(
            f'<text x="{lx + 18}" y="{ly + 10}" fill="{TEXT}" font-size="9.5">'
            f'{_html.escape(s["label"])}</text>'
        )

    out.append("</svg>")
    return "\n".join(out)


STACKED_PALETTE = [
    "#2a78d6", "#d6762a", "#2ca05a", "#a02c8a", "#e34948",
    "#eda100", "#17a2b8", "#6f42c1", "#8c564b", "#898781",
]


def _clamp_angle(angle) -> float:
    """Return a label rotation angle clamped to [0, 90] degrees."""
    try:
        return min(max(float(angle), 0.0), 90.0)
    except (TypeError, ValueError):
        return 35.0


def _label_drop(labels: list[str], angle: float, char_w: float = 5.8) -> int:
    """Vertical space (px) needed below the x-axis for rotated labels.

    Approximates the rendered width of the longest label at 10px
    system-ui and projects it on the vertical axis. Never returns less than
    the historical 52px so existing charts keep their layout.
    """
    import math

    longest = max((len(lbl) for lbl in labels), default=0)
    drop = longest * char_w * math.sin(math.radians(angle)) + 22
    return max(52, int(math.ceil(drop)))


def _x_label(x: float, y: float, label: str, angle: float, fill: str) -> str:
    """Render one x-axis label, rotated by ``angle`` degrees (anchor end)."""
    import html as _html

    if angle <= 0:
        return (
            f'<text x="{x:.1f}" y="{y}" text-anchor="middle" fill="{fill}">'
            f"{_html.escape(label)}</text>"
        )
    return (
        f'<text x="{x:.1f}" y="{y}" text-anchor="end" fill="{fill}" '
        f'transform="rotate(-{angle:g},{x:.1f},{y})">{_html.escape(label)}</text>'
    )


def _filter_iso_week(value, fmt: str = "{year}-W{week:02d}") -> str:
    """Convert a date (``YYYY-MM-DD...`` string or date) to its ISO week label.

    ``"2026-11-09"`` -> ``"2026-W46"``. Uses the ISO week-numbering year, so
    year boundaries are correct (``"2027-01-01"`` -> ``"2026-W53"``).
    Unparseable values are returned unchanged.
    """
    from datetime import date, datetime

    d = value
    if isinstance(value, str):
        try:
            d = datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            return value
    if not isinstance(d, date):
        return str(value)
    year, week, _ = d.isocalendar()
    return fmt.format(year=year, week=week)


def _filter_add_days(value, days: int = 0, fmt: str = "%Y-%m-%d") -> str:
    """Shift a date (``YYYY-MM-DD...`` string or date) by ``days`` and format it.

    ``"2026-11-12" | add_days(7, "%d/%m")`` -> ``"19/11"``. Unparseable values
    are returned unchanged.
    """
    from datetime import date, datetime, timedelta

    d = value
    if isinstance(value, str):
        try:
            d = datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            return value
    if not isinstance(d, date):
        return str(value)
    return (d + timedelta(days=int(days))).strftime(fmt)


SPARK_CHARS = "▁▂▃▄▅▆▇█"


def _filter_sparkline(values, lo: float | None = None, hi: float | None = None,
                      missing: str = "·") -> str:
    """Render a list of numbers as a Unicode sparkline (e.g. ``▃▅▇▆▂``).

    ``lo``/``hi`` pin the scale (e.g. ``0``/``100`` for percentages);
    otherwise the min/max of the present values are used. ``None`` or empty
    values are rendered with ``missing`` so sparse series keep their width.
    """
    if not values:
        return ""
    nums: list[float | None] = []
    for v in values:
        try:
            nums.append(None if v is None or v == "" else float(v))
        except (TypeError, ValueError):
            nums.append(None)
    present = [v for v in nums if v is not None]
    if not present:
        return missing * len(nums)
    vmin = float(lo) if lo is not None else min(present)
    vmax = float(hi) if hi is not None else max(present)
    span = vmax - vmin
    top = len(SPARK_CHARS) - 1
    out = []
    for v in nums:
        if v is None:
            out.append(missing)
        elif span <= 0:
            out.append(SPARK_CHARS[top // 2])
        else:
            idx = round((min(max(v, vmin), vmax) - vmin) / span * top)
            out.append(SPARK_CHARS[idx])
    return "".join(out)


def _filter_stacked_bar_chart_svg(
    rows: list[dict],
    series: list[dict] | None = None,
    title: str = "",
    show_totals: bool = True,
    label_angle: float = 35,
) -> str:
    """Generate a responsive inline SVG stacked (cumulative) bar chart.

    Expects ``rows`` as an ascending-ordered list of dicts, each with a
    ``label`` (x-axis category, e.g. "W44") and one numeric value per series
    key, e.g.::

        rows = [
            {"label": "W43", "OpenShift": 1700, "RHEL": 80},
            {"label": "W44", "OpenShift": 1650, "RHEL": 70},
        ]

    ``series`` is a list of ``{"key": ..., "label": ..., "color": ...}``
    dicts drawn bottom-up in the given order. ``label`` defaults to ``key``
    and ``color`` to a 10-colour palette (stable by position). When
    ``series`` is omitted, it is inferred from the keys of the rows (all
    keys except ``label``, in first-seen order).

    The Y-axis auto-scales from 0 to the padded maximum stacked total. When
    ``show_totals`` is true the total is printed above each bar.

    ``label_angle`` sets the x-axis label rotation in degrees (0 = horizontal,
    90 = vertical). The space below the plot grows with the longest label so
    rotated labels never overlap the legend.
    """
    import html as _html
    import math

    if not rows:
        return ""

    if series is None:
        keys: list[str] = []
        for r in rows:
            for k in r:
                if k != "label" and k not in keys:
                    keys.append(k)
        series = [{"key": k} for k in keys]
    if not series:
        return ""

    series = [
        {
            "key": s["key"],
            "label": str(s.get("label", s["key"])),
            "color": s.get("color") or STACKED_PALETTE[i % len(STACKED_PALETTE)],
        }
        for i, s in enumerate(series)
    ]

    def val(r: dict, key: str) -> int:
        try:
            return max(int(r.get(key, 0) or 0), 0)
        except (TypeError, ValueError):
            return 0

    totals = [sum(val(r, s["key"]) for s in series) for r in rows]
    vmax = max(totals) if totals else 0
    if vmax <= 0:
        vmax = 1
    step = 10 ** max(0, len(str(int(vmax))) - 2)
    ymax = int(math.ceil(vmax * 1.05 / step) * step) if step else vmax
    if ymax <= 0:
        ymax = vmax

    # --- layout (internal viewBox coordinates) ---
    VW = 680
    L, T, B = 52, 36, 268
    R = VW - 12
    pw, ph = R - L, B - T

    n_groups = len(rows)
    n_series = len(series)
    group_w = pw / max(n_groups, 1)
    bar_w = group_w * 0.7

    angle = _clamp_angle(label_angle)
    leg_row_h = 18
    leg_top = B + _label_drop([str(r.get("label", "")) for r in rows], angle)
    n_cols = min(n_series, 3)
    per_col = math.ceil(n_series / 3)
    VH = leg_top + per_col * leg_row_h + 12

    SURFACE = "#fcfcfb"
    GRID = "#e1e0d9"
    AXIS_CLR = "#c3c2b7"
    MUTED = "#898781"
    TEXT = "#52514e"

    def yp(v: float) -> float:
        return B - (v / ymax * ph)

    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {VW} {VH}" width="100%" '
        f'style="display:block;font-family:system-ui,sans-serif;'
        f'font-size:10px;background:{SURFACE}">'
    )

    if title:
        out.append(
            f'<text x="{(L + R) // 2}" y="22" text-anchor="middle" '
            f'font-size="12" font-weight="600" fill="{TEXT}">'
            f'{_html.escape(title)}</text>'
        )

    for i in range(5):
        v = ymax * i / 4
        y = yp(v)
        out.append(
            f'<line x1="{L}" y1="{y:.1f}" x2="{R}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{L - 5}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="{MUTED}" font-variant-numeric="tabular-nums">'
            f'{int(round(v))}</text>'
        )

    out.append(
        f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" '
        f'stroke="{AXIS_CLR}" stroke-width="1"/>'
    )

    for gi, r in enumerate(rows):
        bx = L + gi * group_w + (group_w - bar_w) / 2
        acc = 0
        for s in series:
            v = val(r, s["key"])
            if v <= 0:
                continue
            y_top = yp(acc + v)
            h = yp(acc) - y_top
            out.append(
                f'<rect x="{bx:.1f}" y="{y_top:.1f}" width="{bar_w:.1f}" '
                f'height="{h:.1f}" fill="{s["color"]}">'
                f'<title>{_html.escape(str(r.get("label", gi)))} - '
                f'{_html.escape(s["label"])}: {v}</title></rect>'
            )
            acc += v
        cx = bx + bar_w / 2
        if show_totals and acc > 0:
            out.append(
                f'<text x="{cx:.1f}" y="{yp(acc) - 4:.1f}" text-anchor="middle" '
                f'fill="{TEXT}" font-size="9" font-variant-numeric="tabular-nums">'
                f'{acc}</text>'
            )
        out.append(_x_label(cx, B + 14, str(r.get("label", gi)), angle, MUTED))

    col_w = (VW - L) // n_cols if n_cols else (VW - L)
    for i, s in enumerate(series):
        col = i // per_col
        row = i % per_col
        lx = L + col * col_w
        ly = leg_top + row * leg_row_h
        out.append(
            f'<rect x="{lx}" y="{ly}" width="12" height="12" fill="{s["color"]}"/>'
        )
        out.append(
            f'<text x="{lx + 18}" y="{ly + 10}" fill="{TEXT}" font-size="9.5">'
            f'{_html.escape(s["label"])}</text>'
        )

    out.append("</svg>")
    return "\n".join(out)


def _filter_trend_chart_svg(
    rows: list[dict],
    title: str = "Open backlog",
    value_key: str = "open",
    label_key: str = "date",
    series: list[dict] | None = None,
    label_angle: float = 35,
    y_max: float | None = None,
) -> str:
    """Generate a responsive inline SVG trend chart with one or more lines.

    Expects a list of rows like ``[{"date": "2026-04-06", "open": 304}, ...]``
    (ascending by date). Y-axis auto-scales from 0 to a padded maximum.

    By default a single line is drawn from ``value_key``. To overlay several
    lines, pass ``series`` as a list of dicts, e.g.::

        series=[
            {"key": "open", "label": "Open", "color": "#2a78d6"},
            {"key": "active", "label": "Active", "color": "#d6762a"},
        ]

    When ``series`` is given, ``value_key`` is ignored and a legend is drawn.

    ``label_angle`` sets the x-axis label rotation in degrees. ``y_max`` pins
    the top of the Y-axis (e.g. ``100`` for percentages) instead of
    auto-scaling. Missing values (``None``) break the line instead of being
    plotted as zero, so gaps in sparse series stay visible.
    """
    import html as _html

    if not rows:
        return ""

    labels = [str(r.get(label_key, "")) for r in rows]

    # Resolve the series to plot.
    SERIES_COLORS = ["#2a78d6", "#d6762a", "#2ca05a", "#a02c8a"]
    if series:
        plot_series = []
        for idx, s in enumerate(series):
            key = s.get("key")
            if not key:
                continue
            plot_series.append(
                {
                    "key": key,
                    "label": s.get("label", key),
                    "color": s.get("color", SERIES_COLORS[idx % len(SERIES_COLORS)]),
                }
            )
    else:
        plot_series = [{"key": value_key, "label": value_key, "color": "#2a78d6"}]

    def _num(v):
        if v is None or v == "":
            return None
        return float(v)

    try:
        series_values = [[_num(r.get(s["key"])) for r in rows] for s in plot_series]
    except (ValueError, TypeError):
        return ""
    n = len(labels)
    if n == 0 or not series_values:
        return ""

    import math

    if y_max is not None and float(y_max) > 0:
        top = float(y_max)
    else:
        present = [v for vals in series_values for v in vals if v is not None]
        vmax = max(present) if present else 0.0
        # pad the top ~10% and round up to a "nice" number
        top = vmax * 1.1 if vmax > 0 else 1.0
        magnitude = 10 ** max(0, len(str(int(top))) - 2)
        top = math.ceil(top / magnitude) * magnitude if magnitude else math.ceil(top)
        top = max(top, 1)

    angle = _clamp_angle(label_angle)
    VW = 680
    L, T, B = 52, 36, 250
    R = VW - 14
    pw, ph = R - L, B - T
    VH = B + max(60, _label_drop(labels, angle) + 8)

    SURFACE = "#fcfcfb"
    GRID = "#e1e0d9"
    AXIS_CLR = "#c3c2b7"
    MUTED = "#898781"
    TEXT = "#52514e"

    def xp(i: int) -> int:
        return L + round(i * pw / max(n - 1, 1))

    def yp(v: float) -> int:
        return B - round(v / top * ph)

    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {VW} {VH}" width="100%" '
        f'style="display:block;font-family:system-ui,sans-serif;'
        f'font-size:10px;background:{SURFACE}">'
    )
    out.append(
        f'<text x="{(L + R) // 2}" y="22" text-anchor="middle" '
        f'font-size="12" font-weight="600" fill="{TEXT}">'
        f'{_html.escape(title)}</text>'
    )

    # Y grid + labels (5 steps)
    for k in range(5):
        v = top * k / 4
        y = yp(v)
        out.append(
            f'<line x1="{L}" y1="{y}" x2="{R}" y2="{y}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{L - 5}" y="{y + 4}" text-anchor="end" fill="{MUTED}" '
            f'font-variant-numeric="tabular-nums">{int(v)}</text>'
        )

    # X labels (thin out to avoid overlap)
    stride = max(1, n // 12)
    for i, label in enumerate(labels):
        x = xp(i)
        if i % stride == 0 or i == n - 1:
            out.append(_x_label(x, B + 14, label, angle, MUTED))

    out.append(
        f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" '
        f'stroke="{AXIS_CLR}" stroke-width="1"/>'
    )

    for s, values in zip(plot_series, series_values):
        color = s["color"]
        # Split into contiguous segments so missing values leave a gap.
        segments: list[list[tuple[int, int]]] = [[]]
        for i, v in enumerate(values):
            if v is None:
                if segments[-1]:
                    segments.append([])
                continue
            segments[-1].append((xp(i), yp(v)))
        pts = [p for seg in segments for p in seg]
        for seg in segments:
            if len(seg) < 2:
                continue
            pts_str = " ".join(f"{x},{y}" for x, y in seg)
            out.append(
                f'<polyline points="{pts_str}" fill="none" stroke="{color}" '
                f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
            )
        for x, y in pts:
            out.append(
                f'<circle cx="{x}" cy="{y}" r="5" fill="{SURFACE}" '
                f'stroke="{SURFACE}" stroke-width="2"/>'
            )
            out.append(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{color}"/>')

    # Legend (only when more than one series).
    if len(plot_series) > 1:
        lx = L
        ly = VH - 16
        for s in plot_series:
            color = s["color"]
            label = _html.escape(str(s["label"]))
            out.append(
                f'<line x1="{lx}" y1="{ly}" x2="{lx + 18}" y2="{ly}" '
                f'stroke="{color}" stroke-width="2"/>'
            )
            out.append(f'<circle cx="{lx + 9}" cy="{ly}" r="3" fill="{color}"/>')
            out.append(
                f'<text x="{lx + 24}" y="{ly + 4}" fill="{TEXT}">{label}</text>'
            )
            lx += 24 + len(str(s["label"])) * 7 + 24

    out.append("</svg>")
    return "\n".join(out)


def render_markdown(
    template_name: str,
    search_paths: list[str | Path],
    context: dict,
) -> str:
    env = _build_env(search_paths)
    template = env.get_template(template_name)
    return template.render(**context)


def markdown_to_pdf(
    md_text: str,
    output_path: str,
    css_path: str | Path | None = None,
) -> None:
    html_body = md.markdown(
        md_text,
        extensions=["tables", "fenced_code"],
    )
    css_file = Path(css_path) if css_path else DEFAULT_CSS
    css_content = css_file.read_text() if css_file.exists() else ""

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
{css_content}
</style>
</head>
<body>
{html_body}
</body>
</html>"""

    from weasyprint import HTML

    HTML(string=html_doc).write_pdf(output_path)
