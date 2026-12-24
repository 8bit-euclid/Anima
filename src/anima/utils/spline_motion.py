"""Conservative continuous-time certification of matched planar cubic curves."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from anima.utils.smooth_curve_fit import ExactCubic, ExactPoint, FittedCurve, _split

type _MovingCubic = tuple[ExactCubic, ExactCubic]

_HALF = Fraction(1, 2)
_MAX_SPATIAL_DEPTH = 12
_MAX_TIME_DEPTH = 12
_MAX_WORK = 1_000_000


def _midpoint(first: ExactPoint, second: ExactPoint) -> ExactPoint:
    return ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)


def _split_space(curve: _MovingCubic) -> tuple[_MovingCubic, _MovingCubic]:
    a, b = _split(curve[0], _HALF), _split(curve[1], _HALF)
    return (a[0], b[0]), (a[1], b[1])


def _split_time(curve: _MovingCubic) -> tuple[_MovingCubic, _MovingCubic]:
    a, b = curve
    middle: ExactCubic = (
        _midpoint(a[0], b[0]),
        _midpoint(a[1], b[1]),
        _midpoint(a[2], b[2]),
        _midpoint(a[3], b[3]),
    )
    return (a, middle), (middle, b)


def _derivatives(curve: _MovingCubic) -> tuple[ExactPoint, ...]:
    return tuple((c[i + 1][0] - c[i][0], c[i + 1][1] - c[i][1]) for c in curve for i in range(3))


def _dot(first: ExactPoint, second: ExactPoint) -> Fraction:
    return first[0] * second[0] + first[1] * second[1]


def _monotone(curve: _MovingCubic) -> bool:
    derivatives = _derivatives(curve)
    return any(
        all(point[axis] > 0 for point in derivatives) or all(point[axis] < 0 for point in derivatives)
        for axis in (0, 1)
    )


def _separate(first: _MovingCubic, second: _MovingCubic) -> bool:
    # Each control-point difference is linear in time.
    return any(
        all(max(point[axis] for point in a) < min(point[axis] for point in b) for a, b in zip(left, right))
        for axis in (0, 1)
        for left, right in ((first, second), (second, first))
    )


def _adjacent_separate(first: _MovingCubic, second: _MovingCubic) -> bool:
    end = _midpoint(
        (first[0][3][0] - first[0][2][0], first[0][3][1] - first[0][2][1]),
        (first[1][3][0] - first[1][2][0], first[1][3][1] - first[1][2][1]),
    )
    start = _midpoint(
        (second[0][1][0] - second[0][0][0], second[0][1][1] - second[0][0][1]),
        (second[1][1][0] - second[1][0][0], second[1][1][1] - second[1][0][1]),
    )
    aa, bb, ab = _dot(end, end), _dot(start, start), _dot(end, start)
    if not aa or not bb or aa * bb == ab * ab and ab < 0:
        return False
    # A common positive projection separates both pieces at their shared join.
    direction = (
        end[0] * (bb - ab) + start[0] * (aa - ab),
        end[1] * (bb - ab) + start[1] * (aa - ab),
    )
    if direction == (0, 0):
        direction = end
    return all(_dot(direction, value) > 0 for value in (*_derivatives(first), *_derivatives(second)))


def _validate(components: Sequence[FittedCurve]) -> None:
    if not components:
        raise ValueError("A spline motion needs at least one component.")
    for curve in components:
        if not curve.segments:
            raise ValueError("A spline component needs cubic segments.")
        if any(not isinstance(value, Fraction) for cubic in curve.segments for point in cubic for value in point):
            raise ValueError("Spline control points must use exact rational coordinates.")
        for first, second in zip(curve.segments, curve.segments[1:]):
            if first[-1] != second[0]:
                raise ValueError("Spline segments must be connected.")
        if curve.closed and curve.segments[-1][-1] != curve.segments[0][0]:
            raise ValueError("Closed spline components must be connected at the seam.")


class _Budget:
    def __init__(self) -> None:
        self.remaining = _MAX_WORK

    def consume(self) -> None:
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError("Could not certify spline motion within the work limit.")


def _regular_parts(curve: _MovingCubic, budget: _Budget) -> list[_MovingCubic] | None:
    pending = [(curve, 0)]
    parts: list[_MovingCubic] = []
    while pending:
        item, depth = pending.pop()
        budget.consume()
        if _monotone(item):
            parts.append(item)
            continue
        if depth == _MAX_SPATIAL_DEPTH:
            return None
        left, right = _split_space(item)
        pending.extend(((right, depth + 1), (left, depth + 1)))
    return parts


def _pair(first: _MovingCubic, second: _MovingCubic, adjacent: bool, budget: _Budget) -> bool:
    pending = [(first, second, adjacent, 0)]
    while pending:
        a, b, joined, depth = pending.pop()
        budget.consume()
        separated = _adjacent_separate(a, b) if joined else _separate(a, b)
        if separated:
            continue
        if depth == _MAX_SPATIAL_DEPTH:
            return False
        al, ar = _split_space(a)
        bl, br = _split_space(b)
        pending.extend(
            (
                (al, bl, False, depth + 1),
                (al, br, False, depth + 1),
                (ar, bl, joined, depth + 1),
                (ar, br, False, depth + 1),
            )
        )
    return True


def _certify_interval(
    components: tuple[tuple[_MovingCubic, ...], ...], closed: tuple[bool, ...], budget: _Budget
) -> bool:
    regular: list[list[_MovingCubic]] = []
    for component in components:
        parts: list[_MovingCubic] = []
        for curve in component:
            subdivided = _regular_parts(curve, budget)
            if subdivided is None:
                return False
            parts.extend(subdivided)
        regular.append(parts)
    for i, first in enumerate(regular):
        for j in range(i, len(regular)):
            second = regular[j]
            for a, curve_a in enumerate(first):
                for b, curve_b in enumerate(second):
                    if i == j and b <= a:
                        continue
                    if i == j and closed[i] and a == 0 and b == len(first) - 1:
                        if not _pair(curve_b, curve_a, True, budget):
                            return False
                    elif not _pair(curve_a, curve_b, i == j and b == a + 1, budget):
                        return False
    return True


def certify_spline_motion(source: Sequence[FittedCurve], destination: Sequence[FittedCurve]) -> None:
    """Certify regularity and separation for a matched linear cubic motion.

    Corresponding control points move linearly over the complete interval.
    Components must be supplied in matching order with matching segment counts
    and open/closed status, and control coordinates must be Fractions. Curves
    may contain corners. Each component is proved injective (apart from its
    closed seam), with nonzero one-sided derivatives, and distinct components
    are proved disjoint.

    This does not construct correspondence, establish initial hole containment,
    certify curvature continuity, or account for coordinate rounding.
    Certification is conservative and may reject a safe motion.

    Args:
        source: Matched source components.
        destination: Matched destination components.

    Raises:
        ValueError: If components are incompatible or motion cannot be certified.
    """
    _validate(source)
    _validate(destination)
    if len(source) != len(destination) or any(
        a.closed != b.closed or len(a.segments) != len(b.segments) for a, b in zip(source, destination)
    ):
        raise ValueError("Spline components must have matching topology and segment counts.")
    closed = tuple(curve.closed for curve in source)
    components: list[tuple[_MovingCubic, ...]] = []
    for a, b in zip(source, destination):
        items = list(zip(a.segments, b.segments))
        # A closed component needs at least three pieces so each pair shares at most one join.
        while a.closed and len(items) < 3:
            items = [piece for item in items for piece in _split_space(item)]
        components.append(tuple(items))
    budget = _Budget()
    pending = [(tuple(components), 0)]
    while pending:
        interval, depth = pending.pop()
        if _certify_interval(interval, closed, budget):
            continue
        if depth == _MAX_TIME_DEPTH:
            raise ValueError("Could not certify that the spline motion is regular and simple.")
        divided = tuple(tuple(_split_time(curve) for curve in component) for component in interval)
        pending.append((tuple(tuple(pair[0] for pair in component) for component in divided), depth + 1))
        pending.append((tuple(tuple(pair[1] for pair in component) for component in divided), depth + 1))
