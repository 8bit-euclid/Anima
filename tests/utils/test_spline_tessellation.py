"""Tests for fixed tessellation of certified cubic motion."""

import math
from fractions import Fraction

import pytest

from anima.utils.smooth_curve_fit import FittedCurve, fit_curve
from anima.utils.spline_correspondence import correspond_splines
from anima.utils.spline_tessellation import tessellate_spline_motion


def _curve(points):
    return fit_curve((points,))


def _lerp(a, b, t):
    return tuple(x + t * (y - x) for x, y in zip(a, b))


def _evaluate(curve, t):
    a, b, c, d = curve
    return tuple(
        (1 - t) ** 3 * a[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t**2 * c[i] + t**3 * d[i] for i in range(2)
    )


def _chord_error_squared(point, start, end):
    direction = tuple(b - a for a, b in zip(start, end))
    offset = tuple(a - b for a, b in zip(point, start))
    projection = sum(a * b for a, b in zip(offset, direction)) / sum(a * a for a in direction)
    chord = _lerp(start, end, max(Fraction(0), min(Fraction(1), projection)))
    return sum((a - b) ** 2 for a, b in zip(point, chord))


def test_fixed_subdivision_bounds_error_and_smooth_turning_during_motion():
    source = _curve(((0.0, 0.0), (0.5, 2.0), (2.5, -2.0), (3.0, 0.0)))
    target = _curve(((0.0, 1.0), (0.5, 3.0), (2.5, -1.0), (3.0, 1.0)))
    source, target = correspond_splines(source, target)
    tolerance = 0.01
    angle = math.radians(8)
    first, second = tessellate_spline_motion(source, target, tolerance=tolerance, max_turning_angle=angle)
    assert first.parameter_stops == second.parameter_stops
    assert len(first.segments) == len(second.segments) > 1
    limit = Fraction.from_float(tolerance) ** 2
    for progress in (Fraction(0), Fraction(1, 4), Fraction(1, 2), Fraction(1)):
        pieces = tuple(
            tuple(_lerp(a, b, progress) for a, b in zip(x, y)) for x, y in zip(first.segments, second.segments)
        )
        for piece in pieces:
            for parameter in (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4)):
                assert _chord_error_squared(_evaluate(piece, parameter), piece[0], piece[-1]) <= limit
        vertices = [piece[0] for piece in pieces] + [pieces[-1][-1]]
        for a, b, c in zip(vertices, vertices[1:], vertices[2:]):
            u, v = (float(b[i] - a[i]) for i in range(2)), (float(c[i] - b[i]) for i in range(2))
            u, v = tuple(u), tuple(v)
            turn = abs(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
            assert turn <= angle


def test_rotating_straight_curve_does_not_require_spatial_subdivision():
    source = _curve(((0.0, 0.0), (1 / 3, 0.0), (2 / 3, 0.0), (1.0, 0.0)))
    target = _curve(((0.0, 0.0), (0.0, 1 / 3), (0.0, 2 / 3), (0.0, 1.0)))
    first, second = tessellate_spline_motion(*correspond_splines(source, target))
    assert len(first.segments) == len(second.segments) == 1


def test_nonuniform_straight_controls_do_not_create_spurious_vertices():
    source = _curve(((0.0, 0.0), (0.1, 0.0), (0.9, 0.0), (1.0, 0.0)))
    target = _curve(((0.0, 1.0), (0.1, 1.0), (0.9, 1.0), (1.0, 1.0)))
    first, second = tessellate_spline_motion(*correspond_splines(source, target), tolerance=1e-8)
    assert len(first.segments) == len(second.segments) == 1


def test_different_endpoint_parameterisations_do_not_hide_mid_motion_curvature():
    source = _curve(((0.0, 0.0), (0.1, 0.0), (0.9, 0.0), (1.0, 0.0)))
    target = _curve(((0.0, 0.0), (0.0, 0.9), (0.0, 0.95), (0.0, 1.0)))
    first, second = tessellate_spline_motion(*correspond_splines(source, target), tolerance=1e-3)
    assert len(first.segments) == len(second.segments) > 1
    for a, b in zip(first.segments, second.segments):
        middle = tuple(_lerp(x, y, Fraction(1, 2)) for x, y in zip(a, b))
        for parameter in (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4)):
            assert (
                _chord_error_squared(_evaluate(middle, parameter), middle[0], middle[-1])
                <= Fraction.from_float(1e-3) ** 2
            )


def test_invalid_tolerance_and_mismatched_parameters_are_rejected():
    curve = _curve(((0.0, 0.0), (0.3, 1.0), (0.7, 1.0), (1.0, 0.0)))
    first, second = correspond_splines(curve, curve)
    with pytest.raises(ValueError, match="tolerance"):
        tessellate_spline_motion(first, second, tolerance=0)
    with pytest.raises(ValueError, match="turning angle"):
        tessellate_spline_motion(first, second, max_turning_angle=math.inf)
    missing = FittedCurve(second.segments, second.error_bound_squared, False, second.corner_indices)
    with pytest.raises(ValueError, match="parameter stops"):
        tessellate_spline_motion(first, missing)
