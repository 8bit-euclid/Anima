"""Fixed, error-bounded tessellation of matched cubic motions."""

from __future__ import annotations

import math
from fractions import Fraction

from anima.utils.smooth_curve_fit import DEFAULT_TOLERANCE, ExactCubic, ExactPoint, FittedCurve, _split
from anima.utils.spline_correspondence import _check
from anima.utils.spline_motion import _split_time

_HALF = Fraction(1, 2)
_MAX_DEPTH = 24
_MAX_TIME_DEPTH = 12
_MAX_PIECES = 100_000


def _flat(first: ExactCubic, second: ExactCubic, limit: Fraction) -> bool:
    # Shared chord positions bound each moving control point throughout time.
    for index in (1, 2):
        candidates = {Fraction(index, 3), Fraction(0), Fraction(1)}
        projections: list[Fraction] = []
        for curve in (first, second):
            direction = (curve[3][0] - curve[0][0], curve[3][1] - curve[0][1])
            length = _dot(direction, direction)
            if length:
                difference = (curve[index][0] - curve[0][0], curve[index][1] - curve[0][1])
                position = max(Fraction(0), min(Fraction(1), _dot(difference, direction) / length))
                candidates.add(position)
                projections.append(position)
        if len(projections) == 2:
            candidates.add((projections[0] + projections[1]) / 2)
        if not any(
            all(
                sum(
                    (curve[index][axis] - curve[0][axis] - position * (curve[3][axis] - curve[0][axis])) ** 2
                    for axis in (0, 1)
                )
                <= limit
                for curve in (first, second)
            )
            for position in candidates
        ):
            return False
    return True


def _dot(first: ExactPoint, second: ExactPoint) -> Fraction:
    return first[0] * second[0] + first[1] * second[1]


def _cross(first: ExactPoint, second: ExactPoint) -> Fraction:
    return first[0] * second[1] - first[1] * second[0]


def _turning_bounded(first: ExactCubic, second: ExactCubic, slope: Fraction) -> bool:
    pending = [(first, second, 0)]
    while pending:
        start, end, depth = pending.pop()
        a = tuple((q[0] - p[0], q[1] - p[1]) for p, q in zip(start, start[1:]))
        b = tuple((q[0] - p[0], q[1] - p[1]) for p, q in zip(end, end[1:]))
        uncertain = False
        for i in range(3):
            for j in range(i + 1, 3):
                dots = (_dot(a[i], a[j]), _dot(b[i], b[j]))
                crosses = (_cross(a[i], a[j]), _cross(b[i], b[j]))
                if any(dot < 0 or abs(cross) > slope * dot for dot, cross in zip(dots, crosses)):
                    return False
                # The middle Bernstein coefficients bound the quadratic products over time.
                dot = (_dot(a[i], b[j]) + _dot(b[i], a[j])) / 2
                cross = (_cross(a[i], b[j]) + _cross(b[i], a[j])) / 2
                if dot < 0 or abs(cross) > slope * dot:
                    uncertain = True
        if uncertain:
            if depth == _MAX_TIME_DEPTH:
                return False
            left, right = _split_time((start, end))
            pending.extend(((left[0], left[1], depth + 1), (right[0], right[1], depth + 1)))
    return True


def tessellate_spline_motion(
    source: FittedCurve,
    destination: FittedCurve,
    *,
    tolerance: float = DEFAULT_TOLERANCE,
    max_turning_angle: float = math.radians(2),
) -> tuple[FittedCurve, FittedCurve]:
    """Subdivide a matched cubic motion into fixed, visually bounded chords.

    The returned exact cubics use shared subdivisions for all progress values.
    Each chord is within ``tolerance`` of its moving cubic, and its tangents
    stay within a conservative turning bound when the motion is regular.
    Corners are retained separately. This does not certify regularity, and the
    bounds exclude coordinate conversion and rendering.

    Args:
        source: Matched source cubics with shared parameter stops.
        destination: Matched destination cubics with the same parameter stops.
        tolerance: Positive chord-error bound in coordinate units.
        max_turning_angle: Positive maximum smooth-join turning angle in radians.

    Returns:
        Exactly subdivided source and destination curves.

    Raises:
        ValueError: If inputs are incompatible or bounds cannot be established.
    """
    _check(source)
    _check(destination)
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("The tessellation tolerance must be positive and finite.")
    if not math.isfinite(max_turning_angle) or not 0 < max_turning_angle < math.pi:
        raise ValueError("The tessellation turning angle must be finite and between 0 and pi.")
    if (
        source.closed != destination.closed
        or len(source.segments) != len(destination.segments)
        or source.parameter_stops is None
        or source.parameter_stops != destination.parameter_stops
        or len(source.parameter_stops) != len(source.segments) + 1
        or source.parameter_stops[0] != 0
        or source.parameter_stops[-1] != 1
        or any(not isinstance(value, Fraction) for value in source.parameter_stops)
        or any(a >= b for a, b in zip(source.parameter_stops, source.parameter_stops[1:]))
    ):
        raise ValueError("Spline motions must have matching segments and exact increasing parameter stops.")
    limit = Fraction.from_float(tolerance) ** 2
    # Twice atan(angle / 2) is strictly less than angle.
    slope = Fraction.from_float(max_turning_angle) / 2
    first: list[ExactCubic] = []
    second: list[ExactCubic] = []
    first_corners: list[int] = []
    second_corners: list[int] = []
    stops = [Fraction(0)]
    for index, (a, b) in enumerate(zip(source.segments, destination.segments)):
        if index in source.corner_indices:
            first_corners.append(len(first))
        if index in destination.corner_indices:
            second_corners.append(len(second))
        pending = [(a, b, source.parameter_stops[index], source.parameter_stops[index + 1], 0)]
        while pending:
            left, right, start, end, depth = pending.pop()
            if _flat(left, right, limit) and _turning_bounded(left, right, slope):
                first.append(left)
                second.append(right)
                stops.append(end)
                if len(first) > _MAX_PIECES:
                    raise ValueError("Could not bound spline tessellation within the piece limit.")
                continue
            if depth == _MAX_DEPTH:
                raise ValueError("Could not bound spline tessellation within the subdivision limit.")
            a0, a1 = _split(left, _HALF)
            b0, b1 = _split(right, _HALF)
            middle = (start + end) / 2
            pending.extend(((a1, b1, middle, end, depth + 1), (a0, b0, start, middle, depth + 1)))
    shared = tuple(stops)
    return (
        FittedCurve(tuple(first), source.error_bound_squared, source.closed, tuple(first_corners), shared),
        FittedCurve(tuple(second), destination.error_bound_squared, destination.closed, tuple(second_corners), shared),
    )
