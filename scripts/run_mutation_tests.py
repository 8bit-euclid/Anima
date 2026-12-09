"""Run focused mutation tests in an isolated copy of the project."""

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _validate_file(parser: argparse.ArgumentParser, value: str, directory: str) -> str:
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT / directory) or not path.is_file() or path.suffix != ".py":
        parser.error(f"{value!r} must be a Python file under {directory}/")
    return path.relative_to(ROOT).as_posix()


def main() -> None:
    """Run Mutmut on a selected source file with explicitly selected tests."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Python source file under src/anima/")
    parser.add_argument("--tests", required=True, help="Whitespace-separated test files or pytest node IDs")
    args = parser.parse_args()
    source = _validate_file(parser, args.source, "src/anima")
    try:
        selections = shlex.split(args.tests)
    except ValueError as exc:
        parser.error(str(exc))
    if not selections:
        parser.error("at least one test file is required")
    tests = []
    for selection in selections:
        path, separator, node = selection.partition("::")
        tests.append(_validate_file(parser, path, "tests") + (separator + node if separator else ""))

    with tempfile.TemporaryDirectory(prefix="anima-mutation-") as directory:
        workspace = Path(directory)
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info")
        for name in ("src", "tests", "scripts"):
            shutil.copytree(ROOT / name, workspace / name, ignore=ignore)
        config = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        config += (
            "\n[tool.mutmut]\n"
            'source_paths = ["src/"]\n'
            f"only_mutate = [{json.dumps(source)}]\n"
            f"pytest_add_cli_args_test_selection = {json.dumps(tests)}\n"
            'also_copy = ["scripts/"]\n'
        )
        (workspace / "pyproject.toml").write_text(config, encoding="utf-8")
        command = [sys.executable, "-m", "mutmut"]
        subprocess.run([*command, "run", "--max-children", "2"], cwd=workspace, check=True)
        result = subprocess.run([*command, "results"], cwd=workspace, check=True, text=True, capture_output=True)
        if not result.stdout.strip():
            print("No mutation results require review.")
            return
        print("\nMutation results:", flush=True)
        print(result.stdout, end="", flush=True)
        for line in result.stdout.splitlines():
            name, separator, status = line.strip().partition(":")
            if separator and status.strip() == "survived":
                subprocess.run([*command, "show", name], cwd=workspace, check=True)


if __name__ == "__main__":
    main()
