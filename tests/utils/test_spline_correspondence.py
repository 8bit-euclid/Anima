"""Tests for exact correspondence of fitted cubic curves."""

from fractions import Fraction

import pytest

from anima.utils.smooth_curve_fit import ExactCubic, ExactPoint, FittedCurve, _slice, fit_curve
from anima.utils.spline_correspondence import correspond_splines
from anima.utils.spline_motion import certify_spline_motion


def _point(x: int, y: int) -> ExactPoint:
    return Fraction(x), Fraction(y)


def _line(a: ExactPoint, b: ExactPoint) -> ExactCubic:
    return (
        a,
        ((2 * a[0] + b[0]) / 3, (2 * a[1] + b[1]) / 3),
        ((a[0] + 2 * b[0]) / 3, (a[1] + 2 * b[1]) / 3),
        b,
    )


def _curve(points: tuple[ExactPoint, ...], *, closed: bool = False) -> FittedCurve:
    pairs = zip(points, points[1:] + (points[:1] if closed else ()))
    segments = tuple(_line(a, b) for a, b in pairs)
    corners = tuple(range(0 if closed else 1, len(segments)))
    return FittedCurve(segments, Fraction(0), closed, corners)


def _subdivisions(cubic: ExactCubic, count: int) -> FittedCurve:
    segments = tuple(_slice(cubic, Fraction(i, count), Fraction(i + 1, count)) for i in range(count))
    return FittedCurve(segments, Fraction(0), False, ())


def _evaluate(cubic: ExactCubic, position: Fraction) -> ExactPoint:
    a, b, c, d = cubic
    weights = ((1 - position) ** 3, 3 * position * (1 - position) ** 2, 3 * position**2 * (1 - position), position**3)
    return (
        sum((p[0] * w for p, w in zip((a, b, c, d), weights)), Fraction(0)),
        sum((p[1] * w for p, w in zip((a, b, c, d), weights)), Fraction(0)),
    )


def test_unequal_segment_counts_preserve_curves_and_smooth_blend():
    first = (_point(0, 0), _point(1, 2), _point(3, 2), _point(4, 0))
    second = (_point(0, 1), _point(1, 4), _point(3, 4), _point(4, 1))
    source, target = correspond_splines(_subdivisions(first, 2), _subdivisions(second, 3))
    stops = (Fraction(0), Fraction(1, 3), Fraction(1, 2), Fraction(2, 3), Fraction(1))
    assert len(source.segments) == len(target.segments) == 4
    assert source.parameter_stops == target.parameter_stops == stops
    for curve, original in ((source, first), (target, second)):
        for segment, start, end in zip(curve.segments, stops, stops[1:]):
            assert _evaluate(segment, Fraction(1, 2)) == _evaluate(original, (start + end) / 2)
    middle = tuple(
        tuple(tuple((a + b) / 2 for a, b in zip(pa, pb)) for pa, pb in zip(sa, sb))
        for sa, sb in zip(source.segments, target.segments)
    )
    for i, (a, b) in enumerate(zip(middle, middle[1:]), 1):
        left, right = stops[i] - stops[i - 1], stops[i + 1] - stops[i]
        for axis in (0, 1):
            assert (a[3][axis] - a[2][axis]) / left == (b[1][axis] - b[0][axis]) / right
            assert (a[3][axis] - 2 * a[2][axis] + a[1][axis]) / left**2 == (
                b[2][axis] - 2 * b[1][axis] + b[0][axis]
            ) / right**2
    repeated_source, repeated_target = correspond_splines(source, _subdivisions(second, 3))
    assert repeated_source == source
    assert repeated_target == target
    certify_spline_motion((source,), (target,))


def test_closed_winding_and_seam_are_aligned():
    points = (_point(0, 0), _point(2, 0), _point(2, 2), _point(0, 2))
    source = _curve(points, closed=True)
    target = _curve((points[2], points[1], points[0], points[3]), closed=True)
    matched_source, matched_target = correspond_splines(source, target)
    assert matched_source.segments == matched_target.segments
    assert matched_source.corner_indices == matched_target.corner_indices == (0, 1, 2, 3)
    certify_spline_motion((matched_source,), (matched_target,))


def test_unmatched_corners_are_preserved_and_open_endpoints_are_not_reversed():
    source = _curve((_point(0, 0), _point(1, 0), _point(2, 1)))
    target = _curve((_point(2, 2), _point(1, 2), _point(1, 3), _point(0, 3)))
    matched_source, matched_target = correspond_splines(source, target)
    assert matched_source.segments[0][0] == source.segments[0][0]
    assert matched_target.segments[0][0] == target.segments[0][0]
    assert matched_source.segments[-1][-1] == source.segments[-1][-1]
    assert matched_target.segments[-1][-1] == target.segments[-1][-1]
    assert len(matched_source.corner_indices) == 1
    assert len(matched_target.corner_indices) == 2
    assert len(set(matched_source.corner_indices) & set(matched_target.corner_indices)) == 1
    assert matched_source.segments[matched_source.corner_indices[0]][0] == _point(1, 0)
    assert {matched_target.segments[i][0] for i in matched_target.corner_indices} == {_point(1, 2), _point(1, 3)}


def test_smooth_to_cornered_loop_preserves_both_features():
    source = fit_curve(
        (
            ((1.0, 0.0), (1.0, 0.55), (0.55, 1.0), (0.0, 1.0)),
            ((0.0, 1.0), (-0.55, 1.0), (-1.0, 0.55), (-1.0, 0.0)),
            ((-1.0, 0.0), (-1.0, -0.55), (-0.55, -1.0), (0.0, -1.0)),
            ((0.0, -1.0), (0.55, -1.0), (1.0, -0.55), (1.0, 0.0)),
        ),
        closed=True,
    )
    target = _curve((_point(1, 1), _point(-1, 1), _point(-1, -1), _point(1, -1)), closed=True)
    matched_source, matched_target = correspond_splines(source, target)
    assert not matched_source.corner_indices
    assert len(matched_target.corner_indices) == 4
    assert matched_source.error_bound_squared == source.error_bound_squared
    assert len(matched_source.segments) == len(matched_target.segments)
    certify_spline_motion((matched_source,), (matched_target,))


def test_smooth_seam_stays_smooth_when_cornered_loop_is_rotated():
    original = (
        ((1.0, 0.0), (1.0, 0.55), (0.55, 1.0), (0.0, 1.0)),
        ((0.0, 1.0), (-0.55, 1.0), (-1.0, 0.55), (-1.0, 0.0)),
        ((-1.0, 0.0), (-1.0, -0.55), (-0.55, -1.0), (0.0, -1.0)),
        ((0.0, -1.0), (0.55, -1.0), (1.0, -0.55), (1.0, 0.0)),
    )
    cornered = list(original)
    cornered[0] = (original[0][0], original[0][1], (0.55, 0.9), original[0][3])
    source = fit_curve(original, closed=True)
    target = fit_curve(tuple(cornered), closed=True)
    matched_source, matched_target = correspond_splines(source, target)
    assert 0 not in matched_target.corner_indices
    for curve in (matched_source, matched_target):
        assert curve.parameter_stops is not None
        left = curve.parameter_stops[-1] - curve.parameter_stops[-2]
        right = curve.parameter_stops[1] - curve.parameter_stops[0]
        a, b = curve.segments[-1], curve.segments[0]
        for axis in (0, 1):
            assert (a[3][axis] - a[2][axis]) / left == (b[1][axis] - b[0][axis]) / right
            assert (a[3][axis] - 2 * a[2][axis] + a[1][axis]) / left**2 == (
                b[2][axis] - 2 * b[1][axis] + b[0][axis]
            ) / right**2


def test_rejects_incompatible_curves_and_invalid_corner_metadata():
    opened = _curve((_point(0, 0), _point(1, 0)))
    closed = _curve((_point(0, 0), _point(1, 0), _point(0, 1)), closed=True)
    with pytest.raises(ValueError, match="both closed"):
        correspond_splines(opened, closed)
    invalid = FittedCurve(opened.segments, Fraction(0), False, (0,))
    with pytest.raises(ValueError, match="corner"):
        correspond_splines(invalid, opened)
    kinked = _curve((_point(0, 0), _point(1, 0), _point(1, 1)))
    unmarked = FittedCurve(kinked.segments, Fraction(0), False, ())
    with pytest.raises(ValueError, match="must be C2"):
        correspond_splines(unmarked, unmarked)
    bad_stops = FittedCurve(opened.segments, Fraction(0), False, (), (Fraction(0), Fraction(2)))
    with pytest.raises(ValueError, match="parameter stops"):
        correspond_splines(bad_stops, opened)
    degenerate = _curve((_point(0, 0), _point(1, 0)), closed=True)
    with pytest.raises(ValueError, match="signed area"):
        correspond_splines(degenerate, degenerate)
