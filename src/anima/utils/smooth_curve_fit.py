"""Experimental, error-bounded fitting of planar Bézier curves.

This module does not certify simplicity, separation, or motion between curves.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

type Point = tuple[float, float]
type Cubic = tuple[Point, Point, Point, Point]
type ExactPoint = tuple[Fraction, Fraction]
type ExactCubic = tuple[ExactPoint, ExactPoint, ExactPoint, ExactPoint]

DEFAULT_TOLERANCE = 1 / 768
_SUBDIVISIONS = 32
_MAX_DEPTH = 20


@dataclass(frozen=True)
class FittedCurve:
    """A fitted cubic curve and its certified squared fitting error.

    The rational control points describe the mathematical contour before any
    conversion to Blender coordinates. Corner indices identify the first
    segment after each preserved corner. When present, parameter stops give the
    increasing global parameter at each segment boundary. Otherwise each
    smooth span has uniform segment parameters. Fits produced by ``fit_curve``
    are C2 within those spans.
    """

    segments: tuple[ExactCubic, ...]
    error_bound_squared: Fraction
    closed: bool
    corner_indices: tuple[int, ...]
    parameter_stops: tuple[Fraction, ...] | None = None


def _lerp(a: ExactPoint, b: ExactPoint, t: Fraction) -> ExactPoint:
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def _split(curve: ExactCubic, t: Fraction) -> tuple[ExactCubic, ExactCubic]:
    # Exact subdivision is required for the error certificate.
    a, b, c, d = curve
    ab, bc, cd = _lerp(a, b, t), _lerp(b, c, t), _lerp(c, d, t)
    abc, bcd = _lerp(ab, bc, t), _lerp(bc, cd, t)
    middle = _lerp(abc, bcd, t)
    return (a, ab, abc, middle), (middle, bcd, cd, d)


def _slice(curve: ExactCubic, start: Fraction, end: Fraction) -> ExactCubic:
    if start == 0 and end == 1:
        return curve
    left = curve if end == 1 else _split(curve, end)[0]
    return left if start == 0 else _split(left, start / end)[1]


def _length(curve: ExactCubic) -> float:
    a, b = curve[0], curve[-1]
    return math.hypot(float(b[0] - a[0]), float(b[1] - a[1]))


def _validate(curves: tuple[Cubic, ...], *, closed: bool) -> tuple[ExactCubic, ...]:
    if not curves:
        raise ValueError("A curve needs Bézier segments.")
    if any(not math.isfinite(value) for curve in curves for point in curve for value in point):
        raise ValueError("Bézier coordinates must be finite.")

    def exact_point(point: Point) -> ExactPoint:
        return Fraction.from_float(point[0]), Fraction.from_float(point[1])

    exact: tuple[ExactCubic, ...] = tuple(
        (exact_point(curve[0]), exact_point(curve[1]), exact_point(curve[2]), exact_point(curve[3])) for curve in curves
    )
    for curve, following in zip(exact, exact[1:] + (exact[:1] if closed else ())):
        if curve[-1] != following[0]:
            raise ValueError("Bézier segments must be connected and closed when requested.")
    return exact


def _tangent(curve: ExactCubic, *, start: bool) -> ExactPoint:
    anchor = curve[0] if start else curve[-1]
    others = curve[1:] if start else tuple(reversed(curve[:-1]))
    for point in others:
        vector = (
            (point[0] - anchor[0], point[1] - anchor[1])
            if start
            else (
                anchor[0] - point[0],
                anchor[1] - point[1],
            )
        )
        if vector != (0, 0):
            return vector
    raise ValueError("A constant Bézier segment is not supported.")


def _is_corner(first: ExactCubic, second: ExactCubic) -> bool:
    a, b = _tangent(first, start=False), _tangent(second, start=True)
    dot = a[0] * b[0] + a[1] * b[1]
    cross = a[0] * b[1] - a[1] * b[0]
    return dot <= 0 or cross * cross > Fraction(1, 10**10) * (a[0] ** 2 + a[1] ** 2) * (b[0] ** 2 + b[1] ** 2)


def _parameterise(exact: tuple[ExactCubic, ...]) -> tuple[tuple[ExactCubic, ...], tuple[Fraction, ...]]:
    pieces: list[ExactCubic] = []
    for curve in exact:
        current = [curve]
        for _ in range(_SUBDIVISIONS.bit_length() - 1):
            current = [piece for item in current for piece in _split(item, Fraction(1, 2))]
        pieces.extend(current)
    try:
        chord_lengths = tuple(_length(piece) for piece in pieces)
    except OverflowError as error:
        raise ValueError("Contour coordinates exceed the supported numerical range.") from error
    if any(not math.isfinite(length) for length in chord_lengths):
        raise ValueError("Contour coordinates exceed the supported numerical range.")
    lengths = tuple(Fraction.from_float(length) for length in chord_lengths)
    if any(length == 0 for length in lengths):
        raise ValueError("Contour subdivisions must have nonzero chord length.")
    total = sum(lengths, Fraction(0))
    stops = [Fraction(0)]
    for length in lengths:
        stops.append(stops[-1] + length / total)
    return tuple(pieces), tuple(stops)


def _sample_values(
    pieces: tuple[ExactCubic, ...], stops: tuple[Fraction, ...], count: int, *, closed: bool
) -> tuple[ExactPoint, ...]:
    values: list[ExactPoint] = [pieces[0][0]]
    index = 0
    for i in range(1, count):
        position = Fraction(i, count)
        while stops[index + 1] <= position:
            index += 1
        parameter = (position - stops[index]) / (stops[index + 1] - stops[index])
        point = _split(pieces[index], parameter)[0][-1]
        values.append((Fraction.from_float(float(point[0])), Fraction.from_float(float(point[1]))))
    if not closed:
        values.append(pieces[-1][-1])
    return tuple(values)


def _candidate_closed(
    pieces: tuple[ExactCubic, ...], stops: tuple[Fraction, ...], count: int
) -> tuple[ExactCubic, ...]:
    values: list[tuple[float, float]] = []
    for point in _sample_values(pieces, stops, count, closed=True):
        values.append((float(point[0]), float(point[1])))
    # Periodic uniform cubic B-spline samples equal (previous + 4*current + following)/6.
    matrix = 4 * np.eye(count)
    for i in range(count):
        matrix[i, (i - 1) % count] = matrix[i, (i + 1) % count] = 1
    try:
        with np.errstate(over="raise", invalid="raise"):
            solved = np.linalg.solve(matrix, 6 * np.asarray(values, dtype=np.float64))
    except FloatingPointError as error:
        raise ValueError("Contour fitting exceeded the supported numerical range.") from error
    if not np.all(np.isfinite(solved)):
        raise ValueError("Contour fitting produced non-finite coefficients.")
    coefficients: tuple[ExactPoint, ...] = tuple(
        (Fraction.from_float(float(x)), Fraction.from_float(float(y))) for x, y in solved
    )

    def combine(*terms: tuple[int, ExactPoint], divisor: int) -> ExactPoint:
        return (
            sum((weight * point[0] for weight, point in terms), Fraction(0)) / divisor,
            sum((weight * point[1] for weight, point in terms), Fraction(0)) / divisor,
        )

    segments: list[ExactCubic] = []
    for i in range(count):
        previous, current, following, after = (coefficients[j % count] for j in (i - 1, i, i + 1, i + 2))
        segments.append(
            (
                combine((1, previous), (4, current), (1, following), divisor=6),
                combine((2, current), (1, following), divisor=3),
                combine((1, current), (2, following), divisor=3),
                combine((1, current), (4, following), (1, after), divisor=6),
            )
        )
    return tuple(segments)


def _candidate_open(pieces: tuple[ExactCubic, ...], stops: tuple[Fraction, ...], count: int) -> tuple[ExactCubic, ...]:
    points = _sample_values(pieces, stops, count, closed=False)
    start_tangent = _tangent(pieces[0], start=True)
    end_tangent = _tangent(pieces[-1], start=False)
    start = tuple(3 * start_tangent[i] / (stops[1] * count) for i in (0, 1))
    end = tuple(3 * end_tangent[i] / ((1 - stops[-2]) * count) for i in (0, 1))
    derivatives: list[list[Fraction]] = [[], []]
    for axis in (0, 1):
        # Solve the clamped uniform cubic spline equations exactly.
        diagonals: list[Fraction] = []
        right: list[Fraction] = []
        for i in range(1, count):
            diagonal = Fraction(4) if not diagonals else 4 - 1 / diagonals[-1]
            value = 3 * (points[i + 1][axis] - points[i - 1][axis])
            if i == 1:
                value -= start[axis]
            if i == count - 1:
                value -= end[axis]
            if right:
                value -= right[-1] / diagonals[-1]
            diagonals.append(diagonal)
            right.append(value)
        interior = [Fraction(0)] * (count - 1)
        for i in range(count - 2, -1, -1):
            interior[i] = (right[i] - (interior[i + 1] if i + 1 < len(interior) else 0)) / diagonals[i]
        derivatives[axis] = [start[axis], *interior, end[axis]]
    return tuple(
        (
            points[i],
            (points[i][0] + derivatives[0][i] / 3, points[i][1] + derivatives[1][i] / 3),
            (points[i + 1][0] - derivatives[0][i + 1] / 3, points[i + 1][1] - derivatives[1][i + 1] / 3),
            points[i + 1],
        )
        for i in range(count)
    )


def _bound_pair(first: ExactCubic, second: ExactCubic, limit: Fraction) -> Fraction | None:
    pending = [(first, second, 0)]
    maximum = Fraction(0)
    while pending:
        a, b, depth = pending.pop()
        # A Bézier difference lies in the convex hull of its control-point differences.
        differences = tuple(((p[0] - q[0]), (p[1] - q[1])) for p, q in zip(a, b))
        bounds = tuple(x * x + y * y for x, y in differences)
        bound = max(bounds)
        if bound <= limit:
            maximum = max(maximum, bound)
            continue
        if bounds[0] > limit or bounds[-1] > limit or depth == _MAX_DEPTH:
            return None
        left_a, right_a = _split(a, Fraction(1, 2))
        left_b, right_b = _split(b, Fraction(1, 2))
        pending.extend(((left_a, left_b, depth + 1), (right_a, right_b, depth + 1)))
    return maximum


def _certify(
    pieces: tuple[ExactCubic, ...], stops: tuple[Fraction, ...], fitted: tuple[ExactCubic, ...], limit: Fraction
) -> Fraction | None:
    count = len(fitted)
    first = second = 0
    maximum = Fraction(0)
    while first < len(pieces) and second < count:
        start = max(stops[first], Fraction(second, count))
        end = min(stops[first + 1], Fraction(second + 1, count))
        a = _slice(
            pieces[first],
            (start - stops[first]) / (stops[first + 1] - stops[first]),
            (end - stops[first]) / (stops[first + 1] - stops[first]),
        )
        b = _slice(fitted[second], start * count - second, end * count - second)
        bound = _bound_pair(a, b, limit)
        if bound is None:
            return None
        maximum = max(maximum, bound)
        if end == stops[first + 1]:
            first += 1
        if end == Fraction(second + 1, count):
            second += 1
    return maximum


def fit_curve(curves: tuple[Cubic, ...], *, closed: bool = False, tolerance: float = DEFAULT_TOLERANCE) -> FittedCurve:
    """Fit an open or closed cubic curve within a certified pointwise error.

    The input is reparameterised by positive chord-length estimates. Exact
    rational Bézier bounds certify the resulting pointwise correspondence,
    which also bounds the bidirectional contour distance. The default is
    0.25 pixels for the standard 4K camera, before object transforms. Corners
    are preserved exactly; other joins are treated as smooth when their
    tangent directions differ by at most approximately 0.00057 degrees.

    Args:
        curves: Connected cubic segments.
        closed: Whether the last segment connects to the first.
        tolerance: Positive maximum error in the input coordinate units.

    Returns:
        Rational cubic segments and an upper bound on the squared error.

    Raises:
        ValueError: If the input is unsupported or the fit cannot be certified.
    """
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("The fitting tolerance must be positive and finite.")
    exact = _validate(curves, closed=closed)
    for curve in exact:
        _tangent(curve, start=True)
    corners = [i for i in range(1, len(exact)) if _is_corner(exact[i - 1], exact[i])]
    if closed and _is_corner(exact[-1], exact[0]):
        corners.insert(0, 0)
    periodic = closed and not corners
    if closed and corners:
        offset = corners[0]
        exact = exact[offset:] + exact[:offset]
        corners = sorted((i - offset) % len(exact) for i in corners)
    boundaries = [0, *(i for i in corners if i != 0), len(exact)]
    spans = tuple(exact[a:b] for a, b in zip(boundaries, boundaries[1:]))
    limit = Fraction.from_float(tolerance) ** 2
    result: list[ExactCubic] = []
    corner_indices: list[int] = [0] if closed and corners else []
    maximum = Fraction(0)
    for span in spans:
        if result:
            corner_indices.append(len(result))
        if not periodic and len(span) == 1:
            result.extend(span)
            continue
        pieces, stops = _parameterise(span)
        for count in (32, 64, 128, 256, 512):
            fitted = _candidate_closed(pieces, stops, count) if periodic else _candidate_open(pieces, stops, count)
            bound = _certify(pieces, stops, fitted, limit)
            if bound is not None:
                result.extend(fitted)
                maximum = max(maximum, bound)
                break
        else:
            raise ValueError("Could not certify a smooth curve fit within the tolerance.")
    return FittedCurve(tuple(result), maximum, closed, tuple(corner_indices))
