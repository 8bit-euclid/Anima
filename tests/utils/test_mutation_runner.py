"""Tests for mutation test selection validation."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "run_mutation_tests.py"


@pytest.mark.parametrize(
    ("source", "tests", "message"),
    [
        ("", "tests/animation/test_stagger.py", "must be a Python file under src/anima/"),
        ("src/anima/animation/stagger.py", "", "at least one test file is required"),
        ("src/anima/animation/stagger.py", "src/anima/animation/stagger.py", "must be a Python file under tests/"),
        ("src/anima/animation/stagger.py", "'unterminated", "No closing quotation"),
    ],
)
def test_invalid_mutation_selections_fail_before_running_mutmut(source, tests, message):
    result = subprocess.run(
        [sys.executable, str(RUNNER), "--source", source, "--tests", tests],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert message in result.stderr
