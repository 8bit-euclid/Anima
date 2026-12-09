"""Tests for PNG sequence validation and ffmpeg encoding."""

import io
import json
from pathlib import Path

import pytest

import anima.utils.encode as encode

_PNG_TRAILER = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def _write_frame(path: Path) -> None:
    path.write_bytes(b"PNG" + _PNG_TRAILER)


def _write_manifest(frames_dir: Path, *, frame_end: int = 1, preview: bool = False) -> None:
    (frames_dir / encode.MANIFEST_NAME).write_text(
        json.dumps({"frame_start": 1, "frame_end": frame_end, "fps": 24, "preview": preview})
    )


def test_is_valid_frame_rejects_missing_and_incomplete_files(tmp_path):
    valid = tmp_path / "valid.png"
    invalid = tmp_path / "invalid.png"
    _write_frame(valid)
    invalid.write_bytes(b"PNG")

    assert encode.is_valid_frame(valid)
    assert not encode.is_valid_frame(invalid)
    assert not encode.is_valid_frame(tmp_path / "missing.png")


def test_encode_video_uses_manifest_and_preview_quality(tmp_path, monkeypatch):
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    _write_manifest(frames_dir, preview=True)
    _write_frame(frames_dir / encode.FRAME_PATTERN.format(1))
    captured = {}

    class Process:
        stdout = io.StringIO("frame=1\nfps=24\nspeed=1x\nprogress=end\n")

        def wait(self):
            return 0

    def popen(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return Process()

    monkeypatch.setattr(encode.shutil, "which", lambda _name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(encode.subprocess, "Popen", popen)
    output = tmp_path / "nested" / "video.mp4"

    assert encode.encode_video(frames_dir, output, preset="medium") == output
    assert captured["command"][captured["command"].index("-crf") + 1] == "23"
    assert captured["command"][captured["command"].index("-preset") + 1] == "medium"
    assert captured["command"][-1] == str(output)
    assert output.parent.is_dir()


def test_encode_video_rejects_missing_frames_before_starting_ffmpeg(tmp_path, monkeypatch):
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    _write_manifest(frames_dir, frame_end=2)
    _write_frame(frames_dir / encode.FRAME_PATTERN.format(1))
    monkeypatch.setattr(encode.shutil, "which", lambda _name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(encode.subprocess, "Popen", lambda *_args, **_kwargs: pytest.fail("ffmpeg must not start"))

    with pytest.raises(RuntimeError, match="1 of 2 frames are missing or corrupt"):
        encode.encode_video(frames_dir, tmp_path / "video.mp4")


def test_encode_video_reports_ffmpeg_failure(tmp_path, monkeypatch):
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    _write_manifest(frames_dir)
    _write_frame(frames_dir / encode.FRAME_PATTERN.format(1))

    class Process:
        stdout = io.StringIO("")

        def wait(self):
            return 1

    monkeypatch.setattr(encode.shutil, "which", lambda _name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(encode.subprocess, "Popen", lambda *_args, **_kwargs: Process())

    with pytest.raises(RuntimeError, match="ffmpeg failed"):
        encode.encode_video(frames_dir, tmp_path / "video.mp4")
