import math

import numpy as np


def compute_signed_area(points: list[tuple[float, float]]) -> float:
    """Calculate the signed area of a polygon using the shoelace formula.

    Args:
        points: List of (x, y) tuples representing polygon vertices

    Returns:
        Signed area (positive for CCW, negative for CW winding)
    """
    return 0.5 * sum((x1 * y2 - x2 * y1) for (x1, y1), (x2, y2) in zip(points, points[1:] + [points[0]]))


def _split_cubic_bezier(control_points: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
    p0, p1, p2, p3 = control_points
    p01 = (1 - t) * p0 + t * p1
    p12 = (1 - t) * p1 + t * p2
    p23 = (1 - t) * p2 + t * p3
    p012 = (1 - t) * p01 + t * p12
    p123 = (1 - t) * p12 + t * p23
    point = (1 - t) * p012 + t * p123
    return np.array([p0, p01, p012, point]), np.array([point, p123, p23, p3])


def _stationary_parameters(control_points: np.ndarray) -> list[float]:
    differences = np.diff(control_points, axis=0)
    coefficients = np.stack(
        (
            differences[0],
            2 * (differences[1] - differences[0]),
            differences[0] - 2 * differences[1] + differences[2],
        )
    )
    coordinate = int(np.argmax(np.max(np.abs(coefficients), axis=0)))
    polynomial = coefficients[:, coordinate]
    scale = float(np.max(np.abs(polynomial)))
    if scale == 0.0:
        return []

    tolerance = np.finfo(float).eps * scale * 32
    degree = 2
    while degree > 0 and abs(polynomial[degree]) <= tolerance:
        degree -= 1
    if degree == 0:
        return []

    roots = np.polynomial.polynomial.polyroots(polynomial[: degree + 1])
    speed_scale = max(float(np.linalg.norm(vector)) for vector in differences)
    stationary: list[float] = []
    for root in roots:
        if abs(root.imag) > 1e-8:
            continue
        t = float(root.real)
        if not 0.0 < t < 1.0:
            continue
        s = 1.0 - t
        derivative = s**2 * differences[0] + 2 * s * t * differences[1] + t**2 * differences[2]
        if np.linalg.norm(derivative) <= speed_scale * 1e-8 and all(abs(t - root) > 1e-8 for root in stationary):
            stationary.append(t)
    return sorted(stationary)


def _tangent_cone_width(control_points: np.ndarray) -> float:
    # The cubic's derivative is a convex combination of these vectors, so their cone bounds tangent directions.
    vectors = np.diff(control_points, axis=0)
    lengths = np.linalg.norm(vectors, axis=1)
    scale = float(np.max(lengths))
    if scale == 0.0:
        return 0.0
    vectors = vectors[lengths > 0.0]
    if len(vectors) == 0:
        return 0.0

    angles = np.sort(np.mod(np.arctan2(vectors[:, 1], vectors[:, 0]), 2 * math.pi))
    gaps = np.diff(np.concatenate((angles, [angles[0] + 2 * math.pi])))
    return float(2 * math.pi - np.max(gaps))


def _flatten_cubic_subcurve(control_points: np.ndarray, max_turning_angle: float) -> list[np.ndarray]:
    tangent_width = _tangent_cone_width(control_points)
    if tangent_width < math.pi and tangent_width <= max_turning_angle:
        return [control_points[0], control_points[3]]

    left, right = _split_cubic_bezier(control_points, 0.5)
    return _flatten_cubic_subcurve(left, max_turning_angle)[:-1] + _flatten_cubic_subcurve(right, max_turning_angle)


def flatten_cubic_bezier(
    p0: tuple[float, float],
    h0: tuple[float, float],
    h1: tuple[float, float],
    p1: tuple[float, float],
    max_turning_angle: float,
) -> list[tuple[float, float]]:
    """Flatten a cubic Bezier curve into a polyline with a bounded turning angle per segment.

    The curve is adaptively subdivided until the tangent direction in each interval is bounded by
    `max_turning_angle`. Stationary points are split explicitly so no interval crosses a cusp. Straight curves keep
    only their start point.

    The result includes `p0` but excludes `p1`, so consecutive curves of a closed loop stitch without duplicates.

    Args:
        p0: Curve start point.
        h0: First control point.
        h1: Second control point.
        p1: Curve end point.
        max_turning_angle: Maximum tangent rotation, in radians, across any returned segment.

    Returns:
        The (x, y) sample points along the curve, starting with `p0`.

    Raises:
        ValueError: If `max_turning_angle` is not positive.
    """
    if max_turning_angle <= 0:
        raise ValueError("max_turning_angle must be positive")

    control_points = np.array([p0, h0, h1, p1], dtype=float)
    segments: list[np.ndarray] = []
    remaining = control_points
    previous_t = 0.0
    for stationary_t in _stationary_parameters(control_points):
        relative_t = (stationary_t - previous_t) / (1.0 - previous_t)
        segment, remaining = _split_cubic_bezier(remaining, relative_t)
        # Remove root-finding residuals so neither subcurve crosses a spurious tangent direction at the cusp.
        segment[2] = segment[3]
        remaining[1] = remaining[0]
        segments.append(segment)
        previous_t = stationary_t
    segments.append(remaining)

    samples: list[np.ndarray] = []
    for segment in segments:
        segment_samples = _flatten_cubic_subcurve(segment, max_turning_angle)
        samples.extend(segment_samples if not samples else segment_samples[1:])
    return [(float(x), float(y)) for x, y in samples[:-1]]


def point_in_polygon(point: np.ndarray | tuple[float, float], polygon: np.ndarray) -> bool:
    """Test whether a point lies inside a polygon using the even-odd ray casting rule.

    Args:
        point: The (x, y) point to test.
        polygon: (N, 2) polygon vertices.

    Returns:
        True if the point is inside the polygon.
    """
    x, y = point
    x0, y0 = polygon[:, 0], polygon[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    straddles = (y0 > y) != (y1 > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_cross = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
    return bool(np.count_nonzero(straddles & (x < x_cross)) % 2)
