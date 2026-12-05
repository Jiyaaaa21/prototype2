"""
The Streamlit interface was retired into legacy/. These checks keep it that way: the core (engines, API, tests) must not
depend on Streamlit or Plotly or on legacy/, the requirements say so, and the docs and the dev command point at the new app.
"""
import ast
import os
from pathlib import Path

import pytest

from scripts import dev

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"node_modules", "venv", "ven", ".venv", "legacy", "__pycache__", ".git", "dist"}


def python_files():
    for base in ("src", "scripts", "tests", "config"):
        for path in (ROOT / base).rglob("*.py"):
            if not SKIP & set(path.relative_to(ROOT).parts):
                yield path
    yield from (p for p in ROOT.glob("*.py"))


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module.split(".")[0])
    return mods


def test_the_scan_sees_the_real_project_and_catches_a_forbidden_import(tmp_path):
    files = list(python_files())
    names = {p.name for p in files}
    assert {"app.py", "overview.py", "test_api.py", "dev.py"} <= names and len(files) > 80
    bad = tmp_path / "x.py"
    bad.write_text("import streamlit as st\nfrom plotly import graph_objects\nfrom legacy.dashboard import theme\n")
    assert imported_modules(bad) == {"streamlit", "plotly", "legacy"}


def test_nothing_outside_legacy_imports_streamlit_plotly_or_legacy():
    offenders = {str(p.relative_to(ROOT)): sorted(imported_modules(p) & {"streamlit", "plotly", "legacy"}) for p in python_files()}
    assert {k: v for k, v in offenders.items() if v} == {}


def test_the_moved_files_are_gone_from_their_old_places():
    for old in ("app.py", "src/dashboard", "src/scenarios/scenario_page.py", "tests/test_assessment_ui.py",
                "tests/test_top_kpis.py", "scripts/test_overview_metrics.py"):
        assert not (ROOT / old).exists(), old
    for new in ("legacy/app.py", "legacy/dashboard/overview_page.py", "legacy/scenario_page.py", "legacy/tests/test_top_kpis.py",
                "legacy/README.md", "legacy/requirements-legacy.txt"):
        assert (ROOT / new).exists(), new


def test_the_main_requirements_no_longer_need_streamlit_or_plotly_and_the_legacy_ones_do():
    def names(path):
        return {line.split(">")[0].split("=")[0].strip().lower() for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith(("#", "-"))}
    main, legacy = names(ROOT / "requirements.txt"), names(ROOT / "legacy" / "requirements-legacy.txt")
    assert not {"streamlit", "plotly"} & main
    assert {"streamlit", "plotly"} <= legacy
    assert "-r ../requirements.txt" in (ROOT / "legacy" / "requirements-legacy.txt").read_text(encoding="utf-8")
    assert {"pandas", "fastapi", "uvicorn", "reportlab", "openpyxl"} <= main        # what the API and the reports still need


def test_no_text_file_still_points_at_the_old_streamlit_locations():
    stale = ("src/dashboard", "src.dashboard", "streamlit run app.py", "scenarios/scenario_page")
    hits = []
    for pattern in ("*.py", "*.md", "*.txt", "*.ini", "*.ts", "*.tsx"):
        for path in ROOT.rglob(pattern):
            rel = path.relative_to(ROOT)
            if SKIP & set(rel.parts) or rel.parts[0] in {"web"} and "node_modules" in rel.parts or path.name == "test_repo_layout.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            hits += [f"{rel}: {s}" for s in stale if s in text]
    assert hits == []


def test_the_readme_points_at_the_new_app_and_explains_where_the_old_one_went():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "python scripts/dev.py" in text and "legacy/" in text
    assert "Streamlit stays the primary app" not in text and "still in the classic Streamlit app" not in text


def test_dev_command_runs_the_api_and_the_web_app_in_the_right_folders():
    plan = dev.commands(python="PY", npm="NPM")
    assert plan["api"] == {"cmd": ["PY", str(ROOT / "scripts" / "run_api.py")], "cwd": ROOT}
    assert plan["web"] == {"cmd": ["NPM", "run", "dev"], "cwd": ROOT / "web"}
    assert plan["install"] == {"cmd": ["NPM", "install"], "cwd": ROOT / "web"}
    assert (ROOT / "scripts" / "run_api.py").exists() and (ROOT / "web" / "package.json").exists()


def test_dev_command_uses_npm_cmd_on_windows_and_npm_elsewhere(monkeypatch):
    monkeypatch.setattr(dev.os, "name", "nt")
    assert dev.commands(python="PY")["web"]["cmd"][0] == "npm.cmd"
    monkeypatch.setattr(dev.os, "name", "posix")
    assert dev.commands(python="PY")["web"]["cmd"][0] == "npm"


def test_dev_command_stops_the_whole_process_tree(monkeypatch):
    calls, killed = [], []
    monkeypatch.setattr(dev.subprocess, "run", lambda *a, **k: calls.append(a[0]))
    monkeypatch.setattr(dev.os, "getpgid", lambda pid: pid + 1000, raising=False)
    monkeypatch.setattr(dev.os, "killpg", lambda pgid, sig: killed.append((pgid, sig)), raising=False)

    class P:
        pid = 4321

    monkeypatch.setattr(dev.os, "name", "nt")
    dev.stop(P())
    assert calls == [["taskkill", "/F", "/T", "/PID", "4321"]] and killed == []
    monkeypatch.setattr(dev.os, "name", "posix")
    dev.stop(P())
    assert killed == [(5321, dev.signal.SIGTERM)] and len(calls) == 1          # the whole group, not just the npm shell


def test_dev_command_ignores_a_process_that_already_exited(monkeypatch):
    def gone(pgid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(dev.os, "name", "posix")
    monkeypatch.setattr(dev.os, "getpgid", lambda pid: pid, raising=False)
    monkeypatch.setattr(dev.os, "killpg", gone, raising=False)

    class P:
        pid = 1

    dev.stop(P())                                                                  # must not raise
