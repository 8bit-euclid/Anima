"""Tests for project configuration and lesson path resolution."""

from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import anima.utils.project as project


@pytest.fixture(autouse=True)
def clear_project_caches():
    cached_functions = (
        project.get_project_name,
        project.get_project_root_path,
        project.get_script_path,
        project.get_pyproject_config,
        project.get_pyproject_config_entry,
    )
    for function in cached_functions:
        function.cache_clear()
    yield
    for function in cached_functions:
        function.cache_clear()


def test_get_script_path_uses_existing_environment_override(tmp_path, monkeypatch):
    script = tmp_path / "lesson.py"
    script.write_text("")
    monkeypatch.setenv("ANIMA_SCRIPT", str(script))

    assert project.get_script_path() == script.resolve()


def test_get_script_path_rejects_missing_environment_override(tmp_path, monkeypatch):
    script = tmp_path / "missing.py"
    monkeypatch.setenv("ANIMA_SCRIPT", str(script))

    with pytest.raises(FileNotFoundError, match="ANIMA_SCRIPT"):
        project.get_script_path()


def test_get_script_path_falls_back_to_default_demo(tmp_path, monkeypatch):
    main_script = tmp_path / "src" / "anima" / "main.py"
    main_script.parent.mkdir(parents=True)
    main_script.write_text("")
    monkeypatch.delenv("ANIMA_SCRIPT", raising=False)
    monkeypatch.setattr(project, "get_project_root_path", lambda: tmp_path)

    assert project.get_script_path() == main_script


def test_get_pyproject_config_entry_resolves_nested_values_and_defaults(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "sample"\n[tool.blender]\nversion = "5.1"\n')
    monkeypatch.chdir(tmp_path)

    assert project.get_pyproject_config_entry("tool.blender.version") == "5.1"
    assert project.get_pyproject_config_entry("tool.blender.install-dir", default="") == ""


def test_configure_project_reload_preserves_socket_modules_and_evicts_lesson_modules(monkeypatch):
    modules = {
        name: ModuleType(name)
        for name in (
            "anima.utils.render",
            "anima.utils.socket",
            "anima.utils.socket.server",
            "algebra",
            "algebra.common",
            "unrelated",
        )
    }
    monkeypatch.setattr(project, "sys", SimpleNamespace(modules=modules))
    monkeypatch.setattr(project, "get_project_name", lambda: "anima")
    monkeypatch.setattr(project, "get_course_root", lambda: Path("/courses/algebra"))

    project.configure_project_reload()

    assert "anima.utils.render" not in modules
    assert "anima.utils.socket" in modules
    assert "anima.utils.socket.server" in modules
    assert "algebra" not in modules
    assert "algebra.common" not in modules
    assert "unrelated" in modules
