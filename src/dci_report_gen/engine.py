from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from dci_report_gen.config import ReportConfig

TEMPLATES_DIR = Path(__file__).parent / "templates"

# Placeholder letting one source's query depend on keys found in another source's
# results, e.g. a Jira JQL `key in ({{keys:jobs}})` enriched from DCI job comments.
# The colon makes it survive config-time {{var}} substitution untouched.
_KEYS_PLACEHOLDER = re.compile(r"\{\{keys:(\w+)\}\}")


def _resolve_key_placeholders(
    text: str, fetched: dict[str, list], project: str
) -> tuple[str, bool, int]:
    """Replace `{{keys:<source>}}` with the comma-separated PROJECT-N ticket keys
    found anywhere in that source's already-fetched results. Without a project,
    any Jira-style key (e.g. OCPBUGS-123, RHEL-45) is collected.

    Returns (new_text, had_placeholder, key_count).
    """
    counts: list[int] = []
    prefix = re.escape(project) if project else r"[A-Z][A-Z0-9]+"
    pat = re.compile(rf"\b{prefix}-\d+\b")

    def repl(match: re.Match) -> str:
        result = fetched.get(match.group(1), [])
        keys = sorted(set(pat.findall(json.dumps(result))))
        counts.append(len(keys))
        return ", ".join(keys)

    new_text = _KEYS_PLACEHOLDER.sub(repl, text)
    return new_text, bool(counts), (counts[0] if counts else 0)


class ReportEngine:
    def __init__(self):
        self._fetchers = {}

    def _get_fetcher(self, source_type: str):
        if source_type not in self._fetchers:
            if source_type == "dci":
                from dci_report_gen.fetchers.dci import DCIFetcher

                self._fetchers[source_type] = DCIFetcher()
            elif source_type == "jira":
                from dci_report_gen.fetchers.jira import JiraFetcher

                self._fetchers[source_type] = JiraFetcher()
            elif source_type == "github":
                from dci_report_gen.fetchers.github import GitHubFetcher

                self._fetchers[source_type] = GitHubFetcher()
            elif source_type == "pr_jira_audit":
                from dci_report_gen.fetchers.pr_jira_audit import PrJiraAuditFetcher

                self._fetchers[source_type] = PrJiraAuditFetcher()
            elif source_type == "jira_backlog_trend":
                from dci_report_gen.fetchers.jira_backlog_trend import (
                    JiraBacklogTrendFetcher,
                )

                self._fetchers[source_type] = JiraBacklogTrendFetcher()
            elif source_type == "markdown_table":
                from dci_report_gen.fetchers.markdown_table import (
                    MarkdownTableFetcher,
                )

                self._fetchers[source_type] = MarkdownTableFetcher()
            elif source_type == "google_sheet":
                from dci_report_gen.fetchers.google_sheet import GoogleSheetFetcher

                self._fetchers[source_type] = GoogleSheetFetcher()
            else:
                raise ValueError(f"Unknown source type: {source_type}")
        return self._fetchers[source_type]

    def _fetch(self, source) -> tuple[list, str | None]:
        """Fetch a source. Returns (rows, error).

        A failing source aborts the report, unless it is marked `optional: true`:
        then the error is logged, the source yields no rows, and the message is
        returned so the template can tell "no data" from "fetch failed".
        """
        fetcher = self._get_fetcher(source.type)  # unknown type = config error, always fatal
        try:
            return fetcher.fetch(source), None
        except Exception as exc:
            if not source.optional:
                raise
            error = f"{type(exc).__name__}: {exc}"
            print(f"  WARNING: optional source failed, using no rows ({error})", file=sys.stderr)
            return [], error

    def generate(self, config: ReportConfig, output_path: str, config_path: str | None = None) -> None:
        if config.layout and not config.data:
            raise ValueError("Config has 'layout' but no 'data' block; Jinja2 mode requires both.")
        if config.layout and config.data:
            self._generate_jinja(config, output_path, config_path)
        else:
            self._generate_sections(config, output_path)

    def _generate_jinja(self, config: ReportConfig, output_path: str, config_path: str | None) -> None:
        from dci_report_gen.renderers.jinja import render_markdown, markdown_to_pdf

        fetched = {}
        source_errors: dict[str, str] = {}
        project = config.vars.get("project", "")
        for name, source in config.data.items():
            empty_dep = False
            for attr in ("query", "jql"):
                val = getattr(source, attr)
                if val and "{{keys:" in val:
                    new_val, had, n = _resolve_key_placeholders(val, fetched, project)
                    setattr(source, attr, new_val)
                    if had and n == 0:
                        empty_dep = True
            if empty_dep:
                print(f"  Fetching: {name}... skipped (no referenced keys)", file=sys.stderr)
                fetched[name] = []
                continue
            if source.type == "markdown_table" and config_path:
                # Resolve relative file paths against the config file location.
                source.params = dict(source.params or {})
                source.params.setdefault("base_dir", str(Path(config_path).parent))
            print(f"  Fetching: {name}...", file=sys.stderr)
            rows, error = self._fetch(source)
            if error is not None:
                source_errors[name] = error
            fetched[name] = rows
            print(f"  Got {len(fetched[name])} rows.", file=sys.stderr)

        search_paths = [TEMPLATES_DIR]
        if config_path:
            search_paths.insert(0, str(Path(config_path).parent))

        context = {
            "title": config.title,
            "author": config.author or "",
            "date": config.date,
            **config.vars,
            **config.context,
            **fetched,
            "source_errors": source_errors,
        }

        md_text = render_markdown(config.layout, search_paths, context)

        if output_path.endswith(".pdf"):
            markdown_to_pdf(md_text, output_path)
        else:
            with open(output_path, "w") as f:
                f.write(md_text)

        print(f"Report written to {output_path}", file=sys.stderr)

    def _generate_sections(self, config: ReportConfig, output_path: str) -> None:
        renderer = self._get_renderer(output_path)
        renderer.begin(config.title, config.author, config.date)

        for section in config.sections:
            print(f"  Fetching: {section.name}...", file=sys.stderr)
            data, _ = self._fetch(section.source)
            print(f"  Got {len(data)} rows.", file=sys.stderr)
            renderer.add_section(section.name, data, section.render)

        renderer.finish(output_path)
        print(f"Report written to {output_path}", file=sys.stderr)

    def _get_renderer(self, output_path: str):
        if output_path.endswith(".pdf"):
            from dci_report_gen.renderers.pdf import PDFRenderer

            return PDFRenderer()
        elif output_path.endswith(".md"):
            from dci_report_gen.renderers.markdown import MarkdownRenderer

            return MarkdownRenderer()
        else:
            raise ValueError(
                f"Unknown output format for {output_path}. Use .pdf or .md extension."
            )
