"""Tests for certified open-curve animation."""

import math
from datetime import timedelta

import bpy
import pytest

from anima.animation.action import FCurvePreset
from anima.animation.curve_morph import CurveMorph
from anima.animation.effects import Draw
from anima.animation.scheduler import Scheduler
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.lines import Segment
from anima.primitives.points import Empty


def test_result_is_independent_and_seeking_is_deterministic():
    source = Segment((0, 0), (2, 0))
    destination = Segment((0, 2), (2, 2))
    source.set_color((0.2, 0.3, 0.4))
    effect = CurveMorph(source, destination)
    result = effect.target
    assert result is not source and result is not destination
    assert result.color == pytest.approx(source.color)
    assert result.object.data.materials[0] != source.object.data.materials[0]

    for progress in (0.75, 0.25, 1.0, 0.0, 0.75):
        effect.apply(progress)
        assert tuple(result.point(0)) == pytest.approx((0, 2 * progress, 0))
        assert tuple(result.point(1)) == pytest.approx((2, 2 * progress, 0))
    assert tuple(source.point(0)) == pytest.approx((0, 0, 0))
    assert tuple(destination.point(0)) == pytest.approx((0, 2, 0))
    source.set_color((0.8, 0.7, 0.6))
    assert result.color != pytest.approx(source.color)


def test_fixed_endpoints_and_draw_progress_are_preserved():
    source = BezierCurve((0, 0), (2, 0), control_pts=[(0.5, 1), (1.5, 1)])
    destination = Segment((0, 0), (2, 0))
    effect = CurveMorph(source, destination, max_turning_angle=math.radians(30))
    Draw(effect.target).apply(0.4)
    effect.apply(0.5)
    assert tuple(effect.target.point(0)) == pytest.approx((0, 0, 0))
    assert tuple(effect.target.point(1)) == pytest.approx((2, 0, 0))
    assert effect.target.param_1 == pytest.approx(0.4)
    assert effect.target.length() > 2
    points = effect.target.object.data.splines[0].bezier_points
    for left, right in zip(points, points[1:]):
        a, b = left.co, right.co
        for handle in (left.handle_right, right.handle_left):
            assert abs((b.x - a.x) * (handle.y - a.y) - (b.y - a.y) * (handle.x - a.x)) < 1e-5


def test_uses_world_transforms_and_snapshots_inputs():
    parent = Empty()
    parent.set_location(3, 4, 0)
    source = Segment((0, 0), (1, 0))
    parent.add_child(source)
    destination = Segment((3, 6), (4, 6))
    effect = CurveMorph(source, destination)
    parent.set_location(20, 20, 0)
    effect.apply(0.5)
    assert tuple(effect.target.point(0)) == pytest.approx((3, 5, 0))
    assert tuple(effect.target.point(1)) == pytest.approx((4, 5, 0))


def test_supports_chain_without_joints():
    chain = CurveChain([Segment((0, 0), (1, 1)), Segment((1, 1), (2, 0))], create_joints=False)
    effect = CurveMorph(chain, Segment((0, 2), (2, 2)))
    effect.apply(0)
    assert tuple(effect.target.point(0)) == pytest.approx((0, 0, 0))
    assert tuple(effect.target.point(1)) == pytest.approx((2, 0, 0))


def test_scheduler_can_seek_backwards():
    scheduler = Scheduler()
    scheduler.reset()
    old_frame = bpy.context.scene.frame_current
    try:
        effect = CurveMorph(Segment((0, 0), (2, 0)), Segment((0, 2), (2, 2)))
        action = scheduler.add(effect, timedelta(seconds=1), preset=FCurvePreset.LINEAR)
        for fraction in (0.75, 0.25):
            frame = round(action.start_frame + (action.stop_frame - action.start_frame) * fraction)
            bpy.context.scene.frame_set(frame)
            assert effect.target.point(0).y == pytest.approx(2 * action.track.value_at(frame))
    finally:
        scheduler.reset()
        bpy.context.scene.frame_set(old_frame)


def test_rejects_collapse_and_does_not_create_result():
    source = Segment((0, 0), (1, 0))
    destination = Segment((1, 0), (0, 0))
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="zero-length"):
        CurveMorph(source, destination)
    assert len(bpy.data.objects) == before


def test_rejects_unsupported_geometry():
    source = Segment((0, 0, 1), (1, 0, 1))
    with pytest.raises(ValueError, match="XY plane"):
        CurveMorph(source, Segment((0, 0), (1, 0)))

    loop = CurveLoop([Segment((0, 0), (1, 0)), Segment((1, 0), (0, 1)), Segment((0, 1), (0, 0))])
    with pytest.raises(ValueError, match="Closed"):
        CurveMorph(loop, Segment((0, 0), (1, 0)))


def test_rejects_unsupported_styles():
    source = Segment((0, 0), (1, 0))
    source.set_width_profile(opacity=lambda _: 0.5)
    with pytest.raises(ValueError, match="profile"):
        CurveMorph(source, Segment((0, 1), (1, 1)))


def test_rejects_non_uniform_source_scaling():
    source = Segment((0, 0), (1, 0))
    source.set_scale(2, 1, 1)
    with pytest.raises(ValueError, match="uniform"):
        CurveMorph(source, Segment((0, 1), (2, 1)))


def test_uniform_rotated_scale_preserves_world_width():
    source = Segment((0, 0), (1, 0), width=0.1)
    source.set_scale(2, 2, 1)
    source.set_rotation(0, 0, 0.7)
    effect = CurveMorph(source, Segment((0, 1), (2, 2)))
    assert effect.target.width == pytest.approx(0.2)


def test_rejects_non_uniform_tiny_source_scaling():
    source = Segment((0, 0), (1, 0))
    source.set_scale(1e-10, 5e-10, 1)
    with pytest.raises(ValueError, match="uniform"):
        CurveMorph(source, Segment((0, 1), (1, 1)))


def test_rejects_out_of_plane_curve_transform():
    source = Segment((0, 0), (1, 0))
    source.set_rotation(math.pi / 4, 0, 0)
    with pytest.raises(ValueError, match="XY plane"):
        CurveMorph(source, Segment((0, 1), (1, 1)))


def test_rejects_custom_material():
    source = Segment((0, 0), (1, 0))
    source.set_color((0.2, 0.3, 0.4))
    source.object.data.materials[0].node_tree.nodes.new("ShaderNodeValue")
    with pytest.raises(ValueError, match="custom"):
        CurveMorph(source, Segment((0, 1), (1, 1)))
