"""Tests for resumable Blender frame rendering."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import anima.utils.render as render
import anima.utils.thermal as thermal
from anima.utils.render import RenderSettings

_PNG_TRAILER = b"\x00\x00\x00\x00IEND\xaeB`\x82"


@pytest.fixture
def blender_scene(monkeypatch):
    scene = SimpleNamespace(
        frame_start=1,
        frame_end=2,
        frame_current=7,
        render=SimpleNamespace(fps=24, image_settings=SimpleNamespace()),
    )
    rendered_frames = []

    def set_frame(frame):
        scene.frame_current = frame

    def render_still(**kwargs):
        if scene.raise_on_render:
            raise RuntimeError("render failed")
        Path(scene.render.filepath).write_bytes(b"PNG" + _PNG_TRAILER)
        rendered_frames.append(scene.frame_current)

    scene.frame_set = set_frame
    scene.raise_on_render = False
    fake_bpy = SimpleNamespace(
        context=SimpleNamespace(scene=scene),
        ops=SimpleNamespace(render=SimpleNamespace(render=render_still)),
    )
    monkeypatch.setattr(render, "bpy", fake_bpy)
    monkeypatch.setattr(thermal.shutil, "which", lambda _name: None)
    return scene, rendered_frames


def test_render_sequence_resumes_matching_frames_and_restart_discards_them(tmp_path, blender_scene):
    scene, rendered_frames = blender_scene
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    (frames_dir / "frame_0001.png").write_bytes(b"PNG" + _PNG_TRAILER)
    (frames_dir / "frame_9999.png").write_bytes(b"stale")
    settings = RenderSettings(device="CPU")

    assert render.render_sequence(frames_dir, settings, bit_depth=16) == frames_dir
    assert rendered_frames == [2]
    assert json.loads((frames_dir / render.MANIFEST_NAME).read_text())["bit_depth"] == 16
    assert scene.render.image_settings.color_depth == "16"

    changed_settings = RenderSettings(device="CPU", samples=settings.samples + 1)
    with pytest.raises(RuntimeError, match="different settings"):
        render.render_sequence(frames_dir, changed_settings)

    render.render_sequence(frames_dir, changed_settings, restart=True)
    assert rendered_frames == [2, 1, 2]
    assert not (frames_dir / "frame_9999.png").exists()


def test_render_frame_restores_scene_frame_when_render_fails(tmp_path, blender_scene):
    scene, _ = blender_scene
    scene.raise_on_render = True

    with pytest.raises(RuntimeError, match="render failed"):
        render.render_frame(tmp_path / "still.png", frame=13, bit_depth=16)

    assert scene.frame_current == 7
    assert scene.render.image_settings.color_depth == "16"
