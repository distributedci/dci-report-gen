import pytest

from dci_report_gen.config import ReportConfig, SourceConfig, _parse_source
from dci_report_gen.engine import ReportEngine


class _OkFetcher:
    def fetch(self, source):
        return [{"key": "OCPBUGS-1"}]


class _FailingFetcher:
    def fetch(self, source):
        raise RuntimeError("Jira API error 401")


def _engine(fetchers):
    engine = ReportEngine()
    engine._fetchers.update(fetchers)
    return engine


def _config(tmp_path, data):
    layout = tmp_path / "layout.md.j2"
    layout.write_text(
        "ok={{ ok | length }} status={{ status | length }}"
        "{% if source_errors.status %} error={{ source_errors.status }}{% endif %}"
    )
    return ReportConfig(title="t", sections=[], layout=layout.name, data=data)


def test_parse_source_optional_flag():
    assert _parse_source({"type": "jira", "jql": "x"}).optional is False
    assert (
        _parse_source({"type": "jira", "jql": "x", "optional": True}).optional is True
    )


def test_optional_source_failure_renders_without_rows(tmp_path):
    engine = _engine({"dci": _OkFetcher(), "jira": _FailingFetcher()})
    config = _config(
        tmp_path,
        {
            "ok": SourceConfig(type="dci", query="q"),
            "status": SourceConfig(
                type="jira", jql="key in (OCPBUGS-1)", optional=True
            ),
        },
    )
    out = tmp_path / "out.md"
    engine.generate(config, str(out), str(tmp_path / "config.yaml"))
    assert out.read_text() == "ok=1 status=0 error=RuntimeError: Jira API error 401"


def test_required_source_failure_still_aborts(tmp_path):
    engine = _engine({"dci": _OkFetcher(), "jira": _FailingFetcher()})
    config = _config(
        tmp_path,
        {
            "ok": SourceConfig(type="dci", query="q"),
            "status": SourceConfig(type="jira", jql="key in (OCPBUGS-1)"),
        },
    )
    with pytest.raises(RuntimeError, match="401"):
        engine.generate(config, str(tmp_path / "out.md"), str(tmp_path / "config.yaml"))


def test_source_errors_empty_when_all_sources_succeed(tmp_path):
    engine = _engine({"dci": _OkFetcher(), "jira": _OkFetcher()})
    config = _config(
        tmp_path,
        {
            "ok": SourceConfig(type="dci", query="q"),
            "status": SourceConfig(
                type="jira", jql="key in (OCPBUGS-1)", optional=True
            ),
        },
    )
    out = tmp_path / "out.md"
    engine.generate(config, str(out), str(tmp_path / "config.yaml"))
    assert out.read_text() == "ok=1 status=1"


def test_optional_does_not_hide_unknown_source_type(tmp_path):
    config = _config(tmp_path, {"ok": SourceConfig(type="nope", optional=True)})
    with pytest.raises(ValueError, match="Unknown source type"):
        ReportEngine().generate(
            config, str(tmp_path / "out.md"), str(tmp_path / "config.yaml")
        )
