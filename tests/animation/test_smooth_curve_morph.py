"""Tests for the experimental smooth curve effect."""

import math

import bpy
import pytest

from anima.animation.smooth_curve_morph import SmoothCurveMorph
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.chains import CurveLoop
from anima.primitives.lines import Segment


def test_smooth_open_motion_is_independent_and_seeks_deterministically():
    source = BezierCurve((0, 0), (3, 0), control_pts=[(0.5, 2), (2.5, -2)])
    target = BezierCurve((0, 1), (3, 1), control_pts=[(0.5, 3), (2.5, -1)])
    effect = SmoothCurveMorph(source, target, max_turning_angle=math.radians(8))
    assert effect.target is not source and effect.target is not target
    seen = {}
    for progress in (0, 0.5, 1, 0.25, 0.5):
        effect.apply(progress)
        spline = effect.target.object.data.splines[0]
        points = tuple(tuple(point.co) for point in spline.bezier_points)
        assert points[0] == pytest.approx((0, progress, 0))
        assert points[-1] == pytest.approx((3, progress, 0))
        assert len(points) > 4
        if progress in seen:
            assert points == seen[progress]
        seen[progress] = points
    for a, b, c in zip(seen[0.5], seen[0.5][1:], seen[0.5][2:]):
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        turn = abs(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
        assert turn <= math.radians(8.01)
    assert tuple(source.point(0)) == pytest.approx((0, 0, 0))
    assert tuple(target.point(0)) == pytest.approx((0, 1, 0))


def test_closed_loop_preserves_corners():
    points = ((0, 0), (2, 0), (2, 2), (0, 2))
    loop = CurveLoop(
        [Segment(a, b) for a, b in zip(points, points[1:] + points[:1])],
        create_joints=False,
    )
    effect = SmoothCurveMorph(loop, loop)
    assert isinstance(effect.target, CurveLoop)
    effect.apply(0.5)
    spline = effect.target.curves[0].object.data.splines[0]
    assert {tuple(point.co)[:2] for point in spline.bezier_points[:-1]} == set(points)


def test_straight_open_curve_can_rotate_without_extra_vertices():
    effect = SmoothCurveMorph(Segment((0, 0), (1, 0)), Segment((0, 0), (0, 1)))
    effect.apply(0.5)
    points = effect.target.object.data.splines[0].bezier_points
    assert len(points) == 2
    assert tuple(points[-1].co) == pytest.approx((0.5, 0.5, 0))


def test_default_endpoint_error_is_within_a_quarter_pixel_at_standard_4k():
    source = BezierCurve((0, 0), (3, 0), control_pts=[(0.5, 2), (2.5, -2)])
    target = BezierCurve((0, 1), (3, 1), control_pts=[(0.5, 3), (2.5, -1)])
    effect = SmoothCurveMorph(source, target)
    points = [tuple(point.co)[:2] for point in effect.target.object.data.splines[0].bezier_points]

    def distance(point, a, b):
        x, y = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((point.x - a[0]) * x + (point.y - a[1]) * y) / (x * x + y * y)))
        return math.hypot(point.x - a[0] - t * x, point.y - a[1] - t * y)

    samples = tuple(source.point(i / 256) for i in range(257))
    error = max(min(distance(point, a, b) for a, b in zip(points, points[1:])) for point in samples)
    assert 192 * error <= 0.25


def test_rejects_uncertifiable_motion_before_creating_output():
    source = Segment((0, 0), (1, 0))
    target = Segment((1, 0), (0, 0))
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="certify"):
        SmoothCurveMorph(source, target)
    assert len(bpy.data.objects) == before
