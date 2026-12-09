"""Tests for routing Blender output to the Anima logger."""

import pytest

from anima.diagnostics import logger
from anima.utils.output import route_blender_line


@pytest.fixture
def captured_logs():
    records = []
    sink = logger.add(lambda message: records.append((message.record["level"].name, message.record["message"])))
    yield records
    logger.remove(sink)


@pytest.mark.parametrize(
    ("line", "expected_level", "expected_message"),
    [
        ("02:36.777  render           | WARNING: GPU is hot", "WARNING", "[blender] WARNING: GPU is hot"),
        ("02:36.777  render           | Saved: /tmp/frame.png", "DEBUG", "[blender] Saved: /tmp/frame.png"),
        ("Traceback (most recent call last):", "ERROR", "[blender] Traceback (most recent call last):"),
        ("A regular Blender message", "INFO", "[blender] A regular Blender message"),
    ],
)
def test_route_blender_line_infers_log_level(line, expected_level, expected_message, captured_logs):
    route_blender_line(line)

    assert [(level, message) for level, message in captured_logs] == [(expected_level, expected_message)]


def test_route_blender_line_preserves_anima_formatted_output(capsys, captured_logs):
    line = "15:41:42.379 INFO Anima message"

    route_blender_line(line)

    assert capsys.readouterr().out == f"{line}\n"
    assert captured_logs == []


def test_route_blender_line_ignores_blank_lines(captured_logs):
    route_blender_line(" \t ")

    assert captured_logs == []
