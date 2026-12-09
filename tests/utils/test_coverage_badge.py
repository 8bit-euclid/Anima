"""Tests for coverage badge generation and publication."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "scripts" / "coverage_badge.py"
PUBLISHER = ROOT / "scripts" / "publish_coverage_badge.sh"


def _git(directory, *args):
    return subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize(
    ("percentage", "expected", "width"),
    [(0, "0.0%", 100), (9.96, "10.0%", 108), (83.7624, "83.8%", 108), (100, "100.0%", 114)],
)
def test_coverage_badge_displays_combined_percentage(tmp_path, percentage, expected, width):
    report = tmp_path / "coverage.json"
    badge = tmp_path / "coverage.svg"
    report.write_text(json.dumps({"meta": {"branch_coverage": True}, "totals": {"percent_covered": percentage}}))

    subprocess.run([sys.executable, str(GENERATOR), str(report), str(badge)], check=True)

    svg = ET.fromstring(badge.read_text())
    assert svg.attrib["aria-label"] == f"coverage: {expected}"
    assert svg.find("{http://www.w3.org/2000/svg}title").text == f"coverage: {expected}"
    assert int(svg.attrib["width"]) == width
    assert svg.attrib["height"] == "20"
    rectangles = svg.findall("{http://www.w3.org/2000/svg}g/{http://www.w3.org/2000/svg}rect")
    labels = svg.findall("{http://www.w3.org/2000/svg}g/{http://www.w3.org/2000/svg}text")
    assert [label.text for label in labels] == ["coverage", expected]
    for rectangle, label in zip(rectangles, labels, strict=True):
        x = float(rectangle.get("x", "0"))
        section_width = float(rectangle.attrib["width"])
        assert section_width - float(label.attrib["textLength"]) == 10
        assert abs(float(label.attrib["x"]) - (x + section_width / 2)) <= 1


@pytest.mark.parametrize(
    "report",
    [
        {"meta": {"branch_coverage": False}, "totals": {"percent_covered": 90}},
        {"meta": {"branch_coverage": True}, "totals": {"percent_covered": 101}},
        {"meta": {"branch_coverage": True}, "totals": {"percent_covered": True}},
    ],
)
def test_coverage_badge_rejects_invalid_reports(tmp_path, report):
    source = tmp_path / "coverage.json"
    source.write_text(json.dumps(report))
    result = subprocess.run(
        [sys.executable, str(GENERATOR), str(source), str(tmp_path / "coverage.svg")],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "valid combined line and branch percentage" in result.stderr


def test_publisher_creates_updates_and_skips_stale_badges(tmp_path):
    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    repo.mkdir()
    _git(tmp_path, "init", "--bare", str(remote))
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "remote", "add", "origin", str(remote))
    (repo / "project.txt").write_text("initial")
    _git(repo, "add", "project.txt")
    _git(repo, "commit", "-m", "Initial")
    main_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "origin", "main")
    badge = tmp_path / "coverage.svg"
    badge.write_text("first badge")

    def publish(sha):
        subprocess.run(["bash", str(PUBLISHER), str(badge), sha], cwd=repo, check=True, capture_output=True, text=True)

    def remote_git(*args):
        return _git(tmp_path, f"--git-dir={remote}", *args)

    publish(main_sha)
    first = remote_git("rev-parse", "refs/heads/coverage-badge")
    assert remote_git("ls-tree", "--name-only", first) == "coverage.svg"
    assert remote_git("show", f"{first}:coverage.svg") == "first badge"
    publish(main_sha)
    assert remote_git("rev-parse", "refs/heads/coverage-badge") == first

    badge.write_text("updated badge")
    publish(main_sha)
    updated = remote_git("rev-parse", "refs/heads/coverage-badge")
    assert updated != first
    assert remote_git("show", f"{updated}:coverage.svg") == "updated badge"

    (repo / "project.txt").write_text("new main")
    _git(repo, "commit", "-am", "Advance main")
    _git(repo, "push", "origin", "main")
    badge.write_text("stale badge")
    publish(main_sha)
    assert remote_git("rev-parse", "refs/heads/coverage-badge") == updated
