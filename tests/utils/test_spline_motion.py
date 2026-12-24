"""Continuous certification of matched cubic curve motions."""

from dataclasses import replace
from fractions import Fraction

import pytest

from anima.utils.smooth_curve_fit import ExactCubic, ExactPoint, FittedCurve, fit_curve
from anima.utils.spline_motion import certify_spline_motion


def _point(x: int, y: int) -> ExactPoint:
    return Fraction(x), Fraction(y)


def _line(start: ExactPoint, end: ExactPoint) -> ExactCubic:
    a = tuple((2 * x + y) / 3 for x, y in zip(start, end))
    b = tuple((x + 2 * y) / 3 for x, y in zip(start, end))
    return start, (a[0], a[1]), (b[0], b[1]), end


def _curve(*segments: ExactCubic, closed: bool = False) -> FittedCurve:
    return FittedCurve(segments, Fraction(0), closed, ())


def _square(x: int, y: int, size: int) -> FittedCurve:
    points = (_point(x, y), _point(x + size, y), _point(x + size, y + size), _point(x, y + size))
    return _curve(*(_line(a, b) for a, b in zip(points, points[1:] + points[:1])), closed=True)


def test_certifies_curved_open_motion():
    source = _curve((_point(0, 0), _point(1, 2), _point(2, 2), _point(3, 0)))
    target = _curve((_point(1, 1), _point(2, 3), _point(3, 3), _point(4, 1)))
    certify_spline_motion((source,), (target,))


def test_certifies_motion_that_needs_time_subdivision():
    source = _curve(_line(_point(0, 0), _point(1, 0)))
    target = _curve(_line(_point(0, 0), _point(0, 1)))
    certify_spline_motion((source,), (target,))


def test_certifies_closed_region_with_moving_hole():
    source = (_square(0, 0, 6), _square(2, 2, 1))
    target = (_square(1, 1, 6), _square(3, 3, 1))
    certify_spline_motion(source, target)


def test_certifies_single_cubic_closed_loop():
    curve = _curve((_point(0, 0), _point(3, 0), _point(0, 3), _point(0, 0)), closed=True)
    certify_spline_motion((curve,), (curve,))


def test_certifies_fitted_periodic_curve():
    curve = fit_curve(
        (
            ((1.0, 0.0), (1.0, 0.55), (0.55, 1.0), (0.0, 1.0)),
            ((0.0, 1.0), (-0.55, 1.0), (-1.0, 0.55), (-1.0, 0.0)),
            ((-1.0, 0.0), (-1.0, -0.55), (-0.55, -1.0), (0.0, -1.0)),
            ((0.0, -1.0), (0.55, -1.0), (1.0, -0.55), (1.0, 0.0)),
        ),
        closed=True,
    )
    certify_spline_motion((curve,), (curve,))


def test_rejects_component_collision_between_sampled_frames():
    fixed = _curve(_line(_point(0, -1), _point(0, 1)))
    source = _curve(_line(_point(-1, -1), _point(-1, 1)))
    target = _curve(_line(_point(2, -1), _point(2, 1)))
    with pytest.raises(ValueError, match="certify"):
        certify_spline_motion((fixed, source), (fixed, target))


def test_rejects_holes_that_exchange_positions():
    outer = _square(0, 0, 6)
    left, right = _square(1, 2, 1), _square(4, 2, 1)
    with pytest.raises(ValueError, match="certify"):
        certify_spline_motion((outer, left, right), (outer, right, left))


def test_rejects_temporarily_stationary_curve():
    source = _curve(_line(_point(0, 0), _point(1, 0)))
    target = _curve(_line(_point(0, 0), _point(-2, 0)))
    with pytest.raises(ValueError, match="certify"):
        certify_spline_motion((source,), (target,))


def test_rejects_adjacent_segments_overlapping_during_motion():
    first = _line(_point(0, 0), _point(1, 0))
    source = _curve(first, _line(_point(1, 0), _point(0, 1)))
    target = _curve(first, _line(_point(1, 0), _point(0, -1)))
    with pytest.raises(ValueError, match="certify"):
        certify_spline_motion((source,), (target,))


def test_rejects_self_intersecting_open_curve():
    curve = _curve((_point(0, 0), _point(3, 3), _point(-2, 3), _point(1, 0)))
    with pytest.raises(ValueError, match="certify"):
        certify_spline_motion((curve,), (curve,))


def test_rejects_incompatible_or_disconnected_components():
    line = _curve(_line(_point(0, 0), _point(1, 0)))
    closed = _square(0, 0, 1)
    with pytest.raises(ValueError, match="matching"):
        certify_spline_motion((line,), (closed,))
    disconnected = _curve(_line(_point(0, 0), _point(1, 0)), _line(_point(2, 0), _point(3, 0)))
    with pytest.raises(ValueError, match="connected"):
        certify_spline_motion((disconnected,), (disconnected,))


def test_rejects_inexact_control_coordinates():
    line = _curve(_line(_point(0, 0), _point(1, 0)))
    inexact = replace(line, segments=(tuple(tuple(float(value) for value in point) for point in line.segments[0]),))
    with pytest.raises(ValueError, match="exact rational"):
        certify_spline_motion((inexact,), (inexact,))
