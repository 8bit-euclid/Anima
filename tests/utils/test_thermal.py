"""Tests for NVIDIA GPU status and thermal pausing."""

import subprocess

import pytest

import anima.utils.thermal as thermal


def test_gpu_status_returns_none_when_nvidia_smi_is_unavailable(monkeypatch):
    monkeypatch.setattr(thermal.shutil, "which", lambda _name: None)
    monkeypatch.setattr(
        thermal.subprocess,
        "check_output",
        lambda *_args, **_kwargs: pytest.fail("nvidia-smi must not be called"),
    )

    assert thermal.gpu_status() is None


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("83, 512, 8192\n", thermal.GpuStatus(83, 512, 8192)),
        ("invalid output\n", None),
        ("", None),
    ],
)
def test_gpu_status_parses_or_rejects_probe_output(monkeypatch, output, expected):
    monkeypatch.setattr(thermal.shutil, "which", lambda _name: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(thermal.subprocess, "check_output", lambda *_args, **_kwargs: output)

    assert thermal.gpu_status() == expected


def test_wait_until_cool_polls_until_temperature_reaches_resume_threshold(monkeypatch):
    readings = iter(["84, 100, 1000\n", "76, 100, 1000\n", "72, 100, 1000\n"])
    sleeps = []
    clock = iter([0.0, 5.0])
    monkeypatch.setattr(thermal.shutil, "which", lambda _name: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(thermal.subprocess, "check_output", lambda *_args, **_kwargs: next(readings))
    monkeypatch.setattr(thermal.time, "sleep", sleeps.append)
    monkeypatch.setattr(thermal.time, "monotonic", lambda: next(clock))

    thermal.wait_until_cool(pause_at=83, resume_at=72, poll_seconds=2.5)

    assert sleeps == [2.5, 2.5]


def test_gpu_status_returns_none_when_probe_fails(monkeypatch):
    monkeypatch.setattr(thermal.shutil, "which", lambda _name: "/usr/bin/nvidia-smi")

    def fail_probe(*_args, **_kwargs):
        raise subprocess.CalledProcessError(1, "nvidia-smi")

    monkeypatch.setattr(thermal.subprocess, "check_output", fail_probe)

    assert thermal.gpu_status() is None
