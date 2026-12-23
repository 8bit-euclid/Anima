"""Tests for certified curve animation."""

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


def test_direct_collapse_uses_a_non_degenerate_route():
    source = Segment((0, 0), (1, 0))
    destination = Segment((1, 0), (0, 0))
    effect = CurveMorph(source, destination)
    effect.apply(0.5)
    assert (effect.target.point(1) - effect.target.point(0)).length > 0
    effect.apply(1)
    assert tuple(effect.target.point(0)) == pytest.approx((1, 0, 0))
    assert tuple(effect.target.point(1)) == pytest.approx((0, 0, 0))
    effect.apply(0)
    assert tuple(effect.target.point(0)) == pytest.approx((0, 0, 0))


def test_multistep_route_keeps_endpoints_fixed_and_seeks_deterministically():
    source_points = [(0, 0), (-2, 2), (0, -4), (4, 0)]
    destination_points = [(0, 0), (3, 1), (-2, -2), (4, 0)]
    source = CurveChain([Segment(a, b) for a, b in zip(source_points, source_points[1:])], create_joints=False)
    destination = CurveChain(
        [Segment(a, b) for a, b in zip(destination_points, destination_points[1:])], create_joints=False
    )
    effect = CurveMorph(source, destination)
    samples = {}
    for progress in (0, 1 / 3, 2 / 3, 1, 0.25, 0.75, 0.25):
        effect.apply(progress)
        assert tuple(effect.target.point(0)) == pytest.approx((0, 0, 0))
        assert tuple(effect.target.point(1)) == pytest.approx((4, 0, 0))
        points = tuple(tuple(point.co) for point in effect.target.object.data.splines[0].bezier_points)
        if progress in samples:
            assert points == samples[progress]
        samples[progress] = points
    assert tuple(point[:2] for point in samples[0]) == tuple(source_points)
    assert tuple(point[:2] for point in samples[1]) == tuple(destination_points)
    effect.apply(1 / 3 - 1e-5)
    before = tuple(tuple(point.co) for point in effect.target.object.data.splines[0].bezier_points)
    effect.apply(1 / 3 + 1e-5)
    after = tuple(tuple(point.co) for point in effect.target.object.data.splines[0].bezier_points)
    assert all(abs(a - b) < 1e-4 for p, q in zip(before, after) for a, b in zip(p, q))


def test_scheduler_can_seek_across_multistep_route():
    scheduler = Scheduler()
    scheduler.reset()
    old_frame = bpy.context.scene.frame_current
    try:
        effect = CurveMorph(Segment((0, 0), (1, 0)), Segment((1, 0), (0, 0)))
        action = scheduler.add(effect, timedelta(seconds=1), preset=FCurvePreset.LINEAR)
        positions = {}
        for fraction in (0.25, 0.75, 0.25):
            frame = round(action.start_frame + (action.stop_frame - action.start_frame) * fraction)
            bpy.context.scene.frame_set(frame)
            points = (tuple(effect.target.point(0)), tuple(effect.target.point(1)))
            if frame in positions:
                assert points == positions[frame]
            positions[frame] = points
        assert len(set(positions.values())) == 2
    finally:
        scheduler.reset()
        bpy.context.scene.frame_set(old_frame)


def test_rejects_unsupported_geometry():
    source = Segment((0, 0, 1), (1, 0, 1))
    with pytest.raises(ValueError, match="XY plane"):
        CurveMorph(source, Segment((0, 0), (1, 0)))

    loop = CurveLoop([Segment((0, 0), (1, 0)), Segment((1, 0), (0, 1)), Segment((0, 1), (0, 0))])
    with pytest.raises(ValueError, match="same closure"):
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


def _loop(points):
    return CurveLoop([Segment(a, b) for a, b in zip(points, points[1:] + points[:1])])


def test_closed_loops_match_winding_and_seam_without_mutating_inputs():
    source = _loop([(0, 0), (2, 0), (2, 2), (0, 2)])
    destination = _loop([(3, 2), (3, 0), (1, 0), (1, 2)])
    effect = CurveMorph(source, destination)
    assert isinstance(effect.target, CurveLoop)
    source_start = tuple(source.point(0))
    destination_start = tuple(destination.point(0))
    effect.apply(0)
    samples = [effect.target.point(fraction).copy() for fraction in (0, 0.125, 0.25, 0.5, 0.75, 1)]
    for progress in (0.75, 0.25, 1, 0):
        effect.apply(progress)
        assert tuple(effect.target.point(0)) == pytest.approx(tuple(effect.target.point(1)))
        for fraction, original in zip((0, 0.125, 0.25, 0.5, 0.75, 1), samples):
            expected = (original.x + progress, original.y, original.z)
            assert tuple(effect.target.point(fraction)) == pytest.approx(expected, abs=1e-5)
    assert tuple(source.point(0)) == pytest.approx(source_start)
    assert tuple(destination.point(0)) == pytest.approx(destination_start)


def test_closed_result_has_no_zero_length_seam_and_preserves_draw():
    source = _loop([(0, 0), (2, 0), (2, 2), (0, 2)])
    destination = _loop([(1, 0), (4, 0), (4, 2), (1, 2)])
    effect = CurveMorph(source, destination)
    assert isinstance(effect.target, CurveLoop)
    Draw(effect.target).apply(0.4)
    effect.apply(0.6)
    effect.target.validate_param_state()
    assert effect.target.param_1 == pytest.approx(0.4)
    spline = effect.target.curves[0]
    points = [tuple(point.co) for point in spline.object.data.splines[0].bezier_points]
    assert points[0] == points[-1]
    assert all(a != b for a, b in zip(points, points[1:]))
    assert not spline.object.data.splines[0].use_cyclic_u


def test_closed_loops_with_different_numbers_of_edges():
    source = _loop([(0, 0), (2, 0), (1, 2)])
    destination = _loop([(0, 0), (2, 0), (2, 2), (0, 2)])
    effect = CurveMorph(source, destination)
    assert isinstance(effect.target, CurveLoop)
    for progress in (0, 0.5, 1):
        effect.apply(progress)
        assert tuple(effect.target.point(0)) == pytest.approx(tuple(effect.target.point(1)))
        assert effect.target.length() > 0


@pytest.mark.parametrize(("radius", "source_y", "destination_y"), [(1, 0, 0), (1.6, 1, -1)])
def test_closed_correspondence_can_start_inside_a_destination_edge(radius, source_y, destination_y):
    diagonal = math.sqrt(0.5) * radius
    source = _loop(
        [
            (radius, 0),
            (diagonal, diagonal),
            (0, radius),
            (-diagonal, diagonal),
            (-radius, 0),
            (-diagonal, -diagonal),
            (0, -radius),
            (diagonal, -diagonal),
        ]
    )
    destination = _loop([(radius, radius), (-radius, radius), (-radius, -radius), (radius, -radius)])
    source.set_location(y=source_y)
    destination.set_location(y=destination_y)
    effect = CurveMorph(source, destination)
    effect.apply(0.5)
    points = effect.target.curves[0].object.data.splines[0].bezier_points
    midpoint_y = (source_y + destination_y) / 2
    assert any(
        point.co.x == pytest.approx(radius) and point.co.y == pytest.approx(midpoint_y, abs=1e-6) for point in points
    )


def test_closed_scheduler_can_seek_backwards():
    scheduler = Scheduler()
    scheduler.reset()
    old_frame = bpy.context.scene.frame_current
    try:
        effect = CurveMorph(
            _loop([(0, 0), (2, 0), (2, 2), (0, 2)]),
            _loop([(0, 2), (2, 2), (2, 4), (0, 4)]),
        )
        effect.apply(0)
        start = effect.target.point(0).copy()
        action = scheduler.add(effect, timedelta(seconds=1), preset=FCurvePreset.LINEAR)
        for fraction in (0.75, 0.25):
            frame = round(action.start_frame + (action.stop_frame - action.start_frame) * fraction)
            bpy.context.scene.frame_set(frame)
            assert tuple(effect.target.point(0)) == pytest.approx(
                (start.x, start.y + 2 * action.track.value_at(frame), 0)
            )
    finally:
        scheduler.reset()
        bpy.context.scene.frame_set(old_frame)


def test_closed_inputs_reject_self_intersections():
    source = _loop([(-1, -3), (2, 3), (-3, 2), (-2, 4), (1, 4)])
    destination = _loop([(0, 0), (2, 0), (2, 2), (0, 2)])
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="intersect"):
        CurveMorph(source, destination)
    assert len(bpy.data.objects) == before


def test_closed_morph_finds_route_when_no_direct_seam_can_be_certified():
    source = _loop([(-1, -1), (2, 4), (-4, -2), (3, -4), (4, -2)])
    destination = _loop([(4, 3), (-3, -2), (1, 1), (-2, 1), (-4, 1)])
    effect = CurveMorph(source, destination)
    assert isinstance(effect.target, CurveLoop)
    for progress in (0, 0.5, 1, 0.25, 0):
        effect.apply(progress)
        assert tuple(effect.target.point(0)) == pytest.approx(tuple(effect.target.point(1)))
        assert effect.target.length() > 0
    spline = effect.target.curves[0]
    points = {tuple(point.co)[:2] for point in spline.object.data.splines[0].bezier_points}
    assert {(-1, -1), (2, 4), (-4, -2), (3, -4), (4, -2)} <= points
    effect.apply(1)
    points = {tuple(point.co)[:2] for point in spline.object.data.splines[0].bezier_points}
    assert {(-2, 1), (1, 1), (-3, -2), (4, 3), (-4, 1)} <= points


def test_closed_source_material_is_copied_independently():
    source = _loop([(0, 0), (2, 0), (2, 2), (0, 2)])
    first = source.curves[0]
    first.set_color((0.2, 0.3, 0.4))
    material = first.object.data.materials[0]
    for curve in source.curves[1:]:
        curve.object.data.materials.append(material)
    effect = CurveMorph(source, _loop([(1, 0), (3, 0), (3, 2), (1, 2)]))
    assert isinstance(effect.target, CurveLoop)
    result = effect.target.curves[0]
    assert result.color == pytest.approx(first.color)
    assert result.object.data.materials[0] != material
