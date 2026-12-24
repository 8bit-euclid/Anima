"""Tests for the experimental error-bounded smooth contour fitter."""

import math
from fractions import Fraction

import numpy as np
import pytest
import svgpathtools as svgtools
from scipy.spatial import cKDTree

from anima.utils.smooth_curve_fit import fit_curve


def _ellipse(rx, ry):
    k = 0.5522847498307936
    return (
        ((rx, 0.0), (rx, k * ry), (k * rx, ry), (0.0, ry)),
        ((0.0, ry), (-k * rx, ry), (-rx, k * ry), (-rx, 0.0)),
        ((-rx, 0.0), (-rx, -k * ry), (-k * rx, -ry), (0.0, -ry)),
        ((0.0, -ry), (k * rx, -ry), (rx, -k * ry), (rx, 0.0)),
    )


def _evaluate(curves, count):
    t = np.linspace(0.0, 1.0, count, endpoint=False)[:, None]
    return np.concatenate(
        [
            (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t**2 * c + t**3 * d
            for a, b, c, d in (np.asarray(curve, dtype=float) for curve in curves)
        ]
    )


def _distance_to_edges(points, ring):
    indices = cKDTree(ring).query(points)[1]
    starts = np.stack((ring[(indices - 1) % len(ring)], ring[indices]), axis=1)
    ends = np.stack((ring[indices], ring[(indices + 1) % len(ring)]), axis=1)
    vectors = ends - starts
    parameter = np.clip(np.sum((points[:, None] - starts) * vectors, axis=2) / np.sum(vectors * vectors, axis=2), 0, 1)
    return np.linalg.norm(points[:, None] - (starts + parameter[:, :, None] * vectors), axis=2).min(axis=1).max()


@pytest.mark.parametrize("reverse", [False, True])
def test_fit_is_periodic_c2_and_within_certified_bound(reverse):
    original = _ellipse(3.0, 1.5)
    if reverse:
        original = tuple(tuple(reversed(curve)) for curve in reversed(original))
    fit = fit_curve(original, closed=True)
    assert fit.error_bound_squared <= Fraction.from_float(1 / 768) ** 2
    for a, b in zip(fit.segments, fit.segments[1:] + fit.segments[:1]):
        assert a[3] == b[0]
        for axis in (0, 1):
            assert a[3][axis] - a[2][axis] == b[1][axis] - b[0][axis]
            assert a[3][axis] - 2 * a[2][axis] + a[1][axis] == b[2][axis] - 2 * b[1][axis] + b[0][axis]

    original_points = _evaluate(original, 1024)
    fitted_points = _evaluate(fit.segments, 128)
    observed = max(
        _distance_to_edges(original_points, fitted_points), _distance_to_edges(fitted_points, original_points)
    )
    assert observed <= math.sqrt(float(fit.error_bound_squared)) + 1e-5


def test_rejects_disconnected_segments_and_nonclosed_loop():
    original = _ellipse(1.0, 1.0)
    with pytest.raises(ValueError, match="connected and closed"):
        fit_curve(original[:-1], closed=True)
    with pytest.raises(ValueError, match="connected"):
        fit_curve((original[0], original[2]))


def test_fits_the_tapered_example_within_the_default_tolerance():
    path = svgtools.parse_path(
        "M -3.1,0 C -3.1,-1.2 -2.75,-1.85 -1.9,-1.85 C -0.7,-1.85 1.25,-1.05 2.5,-0.55 "
        "C 3.05,-0.33 3.25,-0.2 3.25,0 C 3.25,0.2 3.05,0.33 2.5,0.55 "
        "C 1.25,1.05 -0.7,1.85 -1.9,1.85 C -2.75,1.85 -3.1,1.2 -3.1,0 Z"
    )
    curves = tuple(
        tuple((point.real, point.imag) for point in (segment.start, segment.control1, segment.control2, segment.end))
        for segment in path
    )
    fit = fit_curve(curves, closed=True)
    assert len(fit.segments) > 32
    assert fit.error_bound_squared <= Fraction.from_float(1 / 768) ** 2
    original_points = _evaluate(curves, 1024)
    fitted_points = _evaluate(fit.segments, 64)
    assert max(
        _distance_to_edges(original_points, fitted_points), _distance_to_edges(fitted_points, original_points)
    ) < (1 / 768)


def test_rejects_an_inconclusive_fit():
    with pytest.raises(ValueError, match="Could not certify"):
        fit_curve(_ellipse(3.0, 1.5), closed=True, tolerance=1e-15)


def test_rejects_nonfinite_contour_coordinates():
    original = list(_ellipse(1.0, 1.0))
    a, _, c, d = original[0]
    original[0] = (a, (math.nan, 0), c, d)
    with pytest.raises(ValueError, match="finite"):
        fit_curve(tuple(original))


@pytest.mark.parametrize("tolerance", [0.0, -1.0, math.inf, math.nan])
def test_rejects_invalid_tolerances(tolerance):
    with pytest.raises(ValueError, match="tolerance"):
        fit_curve(_ellipse(1.0, 1.0), closed=True, tolerance=tolerance)


def test_open_curve_keeps_endpoints_and_has_c2_smooth_joins():
    original = (
        ((0.0, 0.0), (0.3, 1.0), (0.7, 1.0), (1.0, 0.0)),
        ((1.0, 0.0), (1.3, -1.0), (1.7, -1.0), (2.0, 0.0)),
    )
    fit = fit_curve(original)
    assert not fit.closed and not fit.corner_indices
    assert fit.segments[0][0] == original[0][0]
    assert fit.segments[-1][-1] == original[-1][-1]
    assert fit.error_bound_squared <= Fraction.from_float(1 / 768) ** 2
    for a, b in zip(fit.segments, fit.segments[1:]):
        assert a[-1] == b[0]
        for axis in (0, 1):
            assert a[3][axis] - a[2][axis] == b[1][axis] - b[0][axis]
            assert a[3][axis] - 2 * a[2][axis] + a[1][axis] == b[2][axis] - 2 * b[1][axis] + b[0][axis]


def test_open_and_closed_corners_are_preserved_exactly():
    def line(a, b):
        return (a, tuple((2 * x + y) / 3 for x, y in zip(a, b)), tuple((x + 2 * y) / 3 for x, y in zip(a, b)), b)

    vertices = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    lines = tuple(line(a, b) for a, b in zip(vertices, vertices[1:] + vertices[:1]))
    closed = fit_curve(lines, closed=True)
    assert closed.closed and closed.corner_indices == (0, 1, 2, 3)
    assert tuple(segment[0] for segment in closed.segments) == vertices
    assert closed.error_bound_squared == 0
    opened = fit_curve(lines[:2])
    assert not opened.closed and opened.corner_indices == (1,)
    assert opened.segments[0][-1] == opened.segments[1][0] == vertices[1]


def test_closed_curve_with_smooth_input_seam_starts_at_a_real_corner():
    right_to_top, top_to_left, *_ = _ellipse(1.0, 1.0)
    left_to_right = ((-1.0, 0.0), (-0.3, 0.0), (0.3, 0.0), (1.0, 0.0))
    fitted = fit_curve((top_to_left, left_to_right, right_to_top), closed=True)
    assert fitted.corner_indices == (0, 1)
    assert fitted.segments[0][0] == (-1, 0)
    assert fitted.segments[1][0] == (1, 0)
    assert fitted.segments[-1][-1] == fitted.segments[0][0]


def test_open_curve_preserves_a_corner_after_a_smooth_span():
    curves = (
        ((0.0, 0.0), (0.3, 1.0), (0.7, 1.0), (1.0, 0.0)),
        ((1.0, 0.0), (1.3, -1.0), (1.7, -1.0), (2.0, 0.0)),
        ((2.0, 0.0), (2.0, 0.3), (2.0, 0.7), (2.0, 1.0)),
    )
    fitted = fit_curve(curves)
    assert len(fitted.corner_indices) == 1
    index = fitted.corner_indices[0]
    assert fitted.segments[index - 1][-1] == fitted.segments[index][0] == (2, 0)
    assert fitted.segments[-1][-1] == (2, 1)
    outgoing = tuple(fitted.segments[index][1][i] - fitted.segments[index][0][i] for i in range(2))
    incoming = tuple(fitted.segments[index - 1][-1][i] - fitted.segments[index - 1][-2][i] for i in range(2))
    assert outgoing[0] == 0 and outgoing[1] > 0
    assert incoming[0] - incoming[1] * 0.3 == pytest.approx(0, abs=1e-12)
    assert incoming[0] > 0 and incoming[1] > 0


def test_stationary_endpoint_with_limiting_tangent_is_preserved():
    curve = ((0.0, 0.0), (0.0, 0.0), (1.0, 0.0), (1.0, 1.0))
    fitted = fit_curve((curve,))
    assert fitted.segments[0] == curve
    assert fitted.error_bound_squared == 0


def test_tangent_reversal_is_preserved_as_a_corner():
    first = ((0.0, 0.0), (0.3, 0.0), (0.7, 0.0), (1.0, 0.0))
    second = ((1.0, 0.0), (0.7, 0.0), (0.3, 0.0), (0.0, 0.0))
    fitted = fit_curve((first, second))
    assert fitted.corner_indices == (1,)
    assert fitted.segments[0][-1] == fitted.segments[1][0] == (1, 0)


def test_constant_segment_is_rejected():
    with pytest.raises(ValueError, match="constant"):
        fit_curve((((0.0, 0.0),) * 4,))
