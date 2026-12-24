"""Correspondence and conservative continuous-time checks for planar polylines."""

from __future__ import annotations

import math
from collections.abc import Sequence
from fractions import Fraction

from anima.utils.exact_predicates import orientation as _orientation, segments_intersect as _intersects

Point = tuple[float, float]
_RationalPoint = tuple[Fraction, Fraction]
_Motion = tuple[_RationalPoint, _RationalPoint]
_MAX_DEPTH = 24
_MAX_INTERVALS = 8192


def _interpolate_points(points: tuple[Point, ...], parameter: Fraction) -> Point:
    count = len(points) - 1
    scaled = parameter * count
    index = min(int(scaled), count - 1)
    fraction = scaled - index
    a, b = points[index], points[index + 1]
    return (
        float(Fraction.from_float(a[0]) * (1 - fraction) + Fraction.from_float(b[0]) * fraction),
        float(Fraction.from_float(a[1]) * (1 - fraction) + Fraction.from_float(b[1]) * fraction),
    )


def _validate_polylines(source: tuple[Point, ...], destination: tuple[Point, ...], *, closed: bool) -> None:
    for points in (source, destination):
        if len(points) < (3 if closed else 2) or any(not math.isfinite(value) for point in points for value in point):
            raise ValueError("A polyline has too few finite points.")
        if closed and points[0] == points[-1]:
            raise ValueError("Closed polylines must not repeat their first vertex.")


def correspond_polylines(
    source: tuple[Point, ...], destination: tuple[Point, ...], *, closed: bool = False
) -> tuple[tuple[Point, ...], tuple[Point, ...]]:
    """Subdivide two polylines into the same number of ordered edges.

    Every original vertex is retained. The correspondence distributes parameter
    intervals equally over the original edges of each polyline. Closed polylines
    contain each vertex once, without a repeated terminal vertex.

    Args:
        source: Source polyline vertices.
        destination: Destination polyline vertices.
        closed: Whether the last vertex connects back to the first.

    Returns:
        The source and destination with corresponding vertices.

    Raises:
        ValueError: If either polyline has too few finite points.
    """
    _validate_polylines(source, destination, closed=closed)
    if closed:
        source += (source[0],)
        destination += (destination[0],)
    parameters = sorted({Fraction(i, len(points) - 1) for points in (source, destination) for i in range(len(points))})
    result = (
        tuple(_interpolate_points(source, parameter) for parameter in parameters),
        tuple(_interpolate_points(destination, parameter) for parameter in parameters),
    )
    return (result[0][:-1], result[1][:-1]) if closed else result


def correspond_closed_polylines(
    source: tuple[Point, ...], destination: tuple[Point, ...], phase: Fraction
) -> tuple[tuple[Point, ...], tuple[Point, ...], float]:
    """Correspond closed polylines at a destination phase and measure their displacement.

    The phase is measured in equal destination-edge intervals. The score is
    the integral of squared displacement over the shared parameter interval.

    Args:
        source: Source vertices without a repeated closing vertex.
        destination: Destination vertices without a repeated closing vertex.
        phase: Offset around the destination, measured in complete turns.

    Returns:
        Corresponding source and destination vertices, and their displacement score.

    Raises:
        ValueError: If either polyline has too few finite points or repeats its first vertex.
    """
    _validate_polylines(source, destination, closed=True)
    phase %= 1
    source_count, destination_count = len(source), len(destination)
    parameters = sorted(
        {Fraction(i, source_count) for i in range(source_count)}
        | {(Fraction(i, destination_count) - phase) % 1 for i in range(destination_count)}
    )
    source_closed, destination_closed = source + (source[0],), destination + (destination[0],)
    a = tuple(_interpolate_points(source_closed, t) for t in parameters)
    b = tuple(_interpolate_points(destination_closed, (t + phase) % 1) for t in parameters)
    score = 0.0
    for i, t in enumerate(parameters):
        j = (i + 1) % len(parameters)
        end = parameters[i + 1] if i + 1 < len(parameters) else Fraction(1)
        d0 = (a[i][0] - b[i][0], a[i][1] - b[i][1])
        d1 = (a[j][0] - b[j][0], a[j][1] - b[j][1])
        score += float(end - t) * sum(x * x + x * y + y * y for x, y in zip(d0, d1)) / 3
    return a, b, score


def _at(motion: _Motion, time: Fraction) -> _RationalPoint:
    start, end = motion
    return (start[0] + time * (end[0] - start[0]), start[1] + time * (end[1] - start[1]))


def _subtract(a: _RationalPoint, b: _RationalPoint) -> _RationalPoint:
    return (a[0] - b[0], a[1] - b[1])


def _cross(a: _RationalPoint, b: _RationalPoint) -> Fraction:
    return a[0] * b[1] - a[1] * b[0]


def _dot(a: _RationalPoint, b: _RationalPoint) -> Fraction:
    return a[0] * b[0] + a[1] * b[1]


def _quadratic_bounds(values: Sequence[Fraction]) -> tuple[Fraction, Fraction]:
    """Bound a quadratic using its Bernstein coefficients on an interval."""
    start, middle, end = values
    # Moving endpoints are linear in time, so orientation and dot products are quadratic.
    control = 2 * middle - (start + end) / 2
    return min(start, control, end), max(start, control, end)


def _strict_sign(bounds: tuple[Fraction, Fraction]) -> int:
    lower, upper = bounds
    return 1 if lower > 0 else -1 if upper < 0 else 0


def _check_interval(motions: tuple[_Motion, ...], start: Fraction, end: Fraction) -> bool:
    """Prove separation on an interval, or report a sampled collision."""
    middle = (start + end) / 2
    samples = tuple(tuple(_at(motion, time) for motion in motions) for time in (start, middle, end))
    if len(motions) == 2:
        for a, b in samples:
            if a == b:
                raise ValueError("The morph contains a zero-length edge.")
        return any(
            _strict_sign((min(b[axis] - a[axis] for a, b in samples), max(b[axis] - a[axis] for a, b in samples)))
            for axis in (0, 1)
        )

    if len(motions) == 3:
        for a, b, c in samples:
            if _orientation(a, b, c) == 0 and _dot(_subtract(a, b), _subtract(c, b)) > 0:
                raise ValueError("Adjacent edges overlap during the morph.")
        orientations = tuple(_orientation(a, b, c) for a, b, c in samples)
        if _strict_sign(_quadratic_bounds(orientations)):
            return True
        dots = tuple(_dot(_subtract(a, b), _subtract(c, b)) for a, b, c in samples)
        # Collinear adjacent edges can only overlap when both point away from the join in the same direction.
        return _quadratic_bounds(dots)[1] <= 0

    for a, b, c, d in samples:
        if _intersects(a, b, c, d):
            raise ValueError("Non-adjacent edges intersect during the morph.")
    for axis in (0, 1):
        for first, second in (((0, 1), (2, 3)), ((2, 3), (0, 1))):
            if all(
                samples[time][j][axis] - samples[time][i][axis] > 0 for time in (0, 2) for i in first for j in second
            ):
                return True
    for a, b, c, d in ((0, 1, 2, 3), (2, 3, 0, 1)):
        signs = [
            _strict_sign(_quadratic_bounds(tuple(_orientation(sample[a], sample[b], sample[p]) for sample in samples)))
            for p in (c, d)
        ]
        if signs[0] and signs[0] == signs[1]:
            return True
    return False


def _certify(motions: tuple[_Motion, ...]) -> None:
    pending = [(Fraction(0), Fraction(1), 0)]
    checked = 0
    while pending:
        start, end, depth = pending.pop()
        checked += 1
        if _check_interval(motions, start, end):
            continue
        if depth >= _MAX_DEPTH or checked >= _MAX_INTERVALS:
            raise ValueError("Could not certify that the morph remains simple.")
        middle = (start + end) / 2
        pending.extend(((start, middle, depth + 1), (middle, end, depth + 1)))


def polygon_winding(points: tuple[Point, ...]) -> int:
    """Return the orientation of a non-degenerate polygon using exact arithmetic.

    Args:
        points: Polygon vertices without a repeated closing vertex.

    Returns:
        1 for anticlockwise winding, or -1 for clockwise winding.

    Raises:
        ValueError: If the polygon has too few finite points or zero signed area.
    """
    if len(points) < 3 or any(not math.isfinite(value) for point in points for value in point):
        raise ValueError("A polygon needs at least three finite points.")
    rational = tuple((Fraction.from_float(x), Fraction.from_float(y)) for x, y in points)
    area = sum(_cross(point, rational[(i + 1) % len(rational)]) for i, point in enumerate(rational))
    if area == 0:
        raise ValueError("A closed polyline must have non-zero signed area.")
    return 1 if area > 0 else -1


def certify_polyline_morph(source: tuple[Point, ...], destination: tuple[Point, ...], *, closed: bool = False) -> None:
    """Prove a linear polyline morph has no degenerate edges or self-intersections.

    Finite input floats are treated as exact rationals. Bounds are evaluated over
    the entire interval, and inconclusive cases are rejected. Closed polylines
    contain each vertex once, without a repeated terminal vertex.

    Args:
        source: Source polyline vertices.
        destination: Corresponding destination vertices.
        closed: Whether to include the edge from the last vertex to the first.

    Raises:
        ValueError: If the input is invalid, intersects, or cannot be certified.
    """
    if len(source) != len(destination) or len(source) < (3 if closed else 2):
        raise ValueError("Corresponding polylines must have the same number of sufficiently many points.")
    if any(not math.isfinite(value) for points in (source, destination) for point in points for value in point):
        raise ValueError("Polyline coordinates must be finite.")
    if closed:
        polygon_winding(source)
        polygon_winding(destination)
    motions: tuple[_Motion, ...] = tuple(
        (
            (Fraction.from_float(a[0]), Fraction.from_float(a[1])),
            (Fraction.from_float(b[0]), Fraction.from_float(b[1])),
        )
        for a, b in zip(source, destination)
    )
    count = len(motions)
    edges = [(i, (i + 1) % count) for i in range(count if closed else count - 1)]
    for a, b in edges:
        _certify((motions[a], motions[b]))
    for i, (a, b) in enumerate(edges):
        for c, d in edges[i + 1 :]:
            if b == c:
                _certify((motions[a], motions[b], motions[d]))
            elif d == a:
                _certify((motions[c], motions[a], motions[b]))
            else:
                _certify((motions[a], motions[b], motions[c], motions[d]))


def certify_disjoint_morph(
    source_a: tuple[Point, ...],
    destination_a: tuple[Point, ...],
    source_b: tuple[Point, ...],
    destination_b: tuple[Point, ...],
) -> None:
    """Prove that two moving closed contours never touch or cross."""
    for first, second in ((source_a, destination_a), (source_b, destination_b)):
        if len(first) != len(second) or len(first) < 3:
            raise ValueError("Corresponding contours must have equal numbers of vertices.")
        if any(not math.isfinite(value) for ring in (first, second) for point in ring for value in point):
            raise ValueError("Contour coordinates must be finite.")
    motions = tuple(
        tuple(
            (
                (Fraction.from_float(a[0]), Fraction.from_float(a[1])),
                (Fraction.from_float(b[0]), Fraction.from_float(b[1])),
            )
            for a, b in zip(source, destination)
        )
        for source, destination in ((source_a, destination_a), (source_b, destination_b))
    )
    a, b = motions
    for i in range(len(a)):
        for j in range(len(b)):
            _certify((a[i], a[(i + 1) % len(a)], b[j], b[(j + 1) % len(b)]))
