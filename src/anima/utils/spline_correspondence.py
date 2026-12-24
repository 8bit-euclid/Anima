"""Experimental correspondence for fitted planar cubic curves."""

from __future__ import annotations

import math
from bisect import bisect_right
from fractions import Fraction

from anima.utils.smooth_curve_fit import ExactCubic, ExactPoint, FittedCurve, _slice
from anima.utils.spline_motion import _validate


def _check(curve: FittedCurve) -> None:
    _validate((curve,))
    count = len(curve.segments)
    if tuple(sorted(set(curve.corner_indices))) != curve.corner_indices or any(
        index < (0 if curve.closed else 1) or index >= count for index in curve.corner_indices
    ):
        raise ValueError("Invalid spline corner indices.")
    stops = curve.parameter_stops
    if stops is not None and (
        len(stops) != count + 1
        or stops[0] != 0
        or stops[-1] != 1
        or any(not isinstance(value, Fraction) for value in stops)
        or any(a >= b for a, b in zip(stops, stops[1:]))
    ):
        raise ValueError("Spline parameter stops must be strictly increasing exact fractions from zero to one.")
    joins = range(count) if curve.closed else range(1, count)
    for index in joins:
        if index in curve.corner_indices:
            continue
        previous, following = curve.segments[(index - 1) % count], curve.segments[index]
        left = right = Fraction(1)
        if stops is not None:
            left = stops[index] - stops[index - 1] if index else stops[-1] - stops[-2]
            right = stops[index + 1] - stops[index]
        for axis in (0, 1):
            if (previous[3][axis] - previous[2][axis]) / left != (following[1][axis] - following[0][axis]) / right or (
                previous[3][axis] - 2 * previous[2][axis] + previous[1][axis]
            ) / left**2 != (following[2][axis] - 2 * following[1][axis] + following[0][axis]) / right**2:
                raise ValueError("Spline joins not marked as corners must be C2.")


def _reverse(curve: FittedCurve) -> FittedCurve:
    count = len(curve.segments)
    segments = tuple((c[3], c[2], c[1], c[0]) for c in reversed(curve.segments))
    corners = tuple(sorted((count - index) % count for index in curve.corner_indices))
    stops = None if curve.parameter_stops is None else tuple(1 - value for value in reversed(curve.parameter_stops))
    return FittedCurve(segments, curve.error_bound_squared, curve.closed, corners, stops)


def _rotate(curve: FittedCurve, offset: int) -> FittedCurve:
    count = len(curve.segments)
    corners = tuple(sorted((index - offset) % count for index in curve.corner_indices))
    stops = None
    if curve.parameter_stops is not None:
        widths = tuple(b - a for a, b in zip(curve.parameter_stops, curve.parameter_stops[1:]))
        positions = [Fraction(0)]
        for width in widths[offset:] + widths[:offset]:
            positions.append(positions[-1] + width)
        stops = tuple(positions)
    return FittedCurve(
        curve.segments[offset:] + curve.segments[:offset], curve.error_bound_squared, curve.closed, corners, stops
    )


def _cross(a: ExactPoint, b: ExactPoint) -> Fraction:
    return a[0] * b[1] - a[1] * b[0]


def _area(curve: FittedCurve) -> Fraction:
    result = Fraction(0)
    for a, b, c, d in curve.segments:
        coefficients: tuple[ExactPoint, ...] = (
            a,
            (3 * (b[0] - a[0]), 3 * (b[1] - a[1])),
            (3 * (c[0] - 2 * b[0] + a[0]), 3 * (c[1] - 2 * b[1] + a[1])),
            (d[0] - 3 * c[0] + 3 * b[0] - a[0], d[1] - 3 * c[1] + 3 * b[1] - a[1]),
        )
        result += sum(
            (
                Fraction(j, i + j) * _cross(first, second)
                for i, first in enumerate(coefficients)
                for j, second in enumerate(coefficients)
                if j
            ),
            Fraction(0),
        )
    return result / 2


def _parameters(curve: FittedCurve) -> tuple[Fraction, ...]:
    if curve.parameter_stops is not None:
        return curve.parameter_stops
    count = len(curve.segments)
    if not curve.corner_indices:
        return tuple(Fraction(i, count) for i in range(count + 1))
    boundaries = (0, *(i for i in curve.corner_indices if i), count)
    lengths: list[Fraction] = []
    for start, end in zip(boundaries, boundaries[1:]):
        try:
            length = math.fsum(
                math.hypot(float(b[0] - a[0]), float(b[1] - a[1]))
                for segment in curve.segments[start:end]
                for a, b in zip(segment, segment[1:])
            )
        except OverflowError as error:
            raise ValueError("Spline coordinates exceed the supported numerical range.") from error
        if not math.isfinite(length) or length <= 0:
            raise ValueError("Spline spans must have finite, nonzero estimated lengths.")
        lengths.append(Fraction.from_float(length))
    total = sum(lengths, Fraction(0))
    result = [Fraction(0)]
    for (start, end), length in zip(zip(boundaries, boundaries[1:]), lengths):
        step = length / (total * (end - start))
        for _ in range(start, end):
            result.append(result[-1] + step)
    return tuple(result)


def _point_at(curve: FittedCurve, stops: tuple[Fraction, ...], position: Fraction) -> tuple[float, float]:
    index = min(bisect_right(stops, position) - 1, len(curve.segments) - 1)
    parameter = float((position - stops[index]) / (stops[index + 1] - stops[index]))
    a, b, c, d = curve.segments[index]
    weights = (
        (1 - parameter) ** 3,
        3 * parameter * (1 - parameter) ** 2,
        3 * parameter**2 * (1 - parameter),
        parameter**3,
    )
    try:
        coordinates = tuple(
            math.fsum(float(point[axis]) * weight for point, weight in zip((a, b, c, d), weights)) for axis in (0, 1)
        )
    except OverflowError as error:
        raise ValueError("Spline coordinates exceed the supported numerical range.") from error
    if not all(math.isfinite(value) for value in coordinates):
        raise ValueError("Spline coordinates exceed the supported numerical range.")
    return coordinates[0], coordinates[1]


def _seam(source: FittedCurve, destination: FittedCurve) -> FittedCurve:
    source_stops = _parameters(source)
    samples = tuple(_point_at(source, source_stops, Fraction(i, 32)) for i in range(32))
    candidates = (
        destination.corner_indices
        if source.corner_indices and destination.corner_indices
        else range(len(destination.segments))
    )
    best: FittedCurve | None = None
    best_score = math.inf
    for offset in candidates:
        candidate = _rotate(destination, offset)
        stops = _parameters(candidate)
        values = tuple(_point_at(candidate, stops, Fraction(i, 32)) for i in range(32))
        try:
            score = math.fsum((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 for a, b in zip(samples, values))
        except OverflowError as error:
            raise ValueError("Spline coordinates exceed the supported numerical range.") from error
        if not math.isfinite(score):
            raise ValueError("Spline coordinates exceed the supported numerical range.")
        if best is None or score < best_score:
            best, best_score = candidate, score
    assert best is not None
    return best


def _match_corners(
    source: tuple[Fraction, ...], destination: tuple[Fraction, ...]
) -> tuple[tuple[Fraction, Fraction], ...]:
    if len(source) > len(destination):
        return tuple((b, a) for a, b in _match_corners(destination, source))
    # Match every corner on the smaller side to an ordered subset on the larger side.
    previous: list[tuple[Fraction, tuple[tuple[Fraction, Fraction], ...]] | None] = [
        (Fraction(0), ()) for _ in range(len(destination) + 1)
    ]
    for a in source:
        current: list[tuple[Fraction, tuple[tuple[Fraction, Fraction], ...]] | None] = [None]
        for j, b in enumerate(destination, 1):
            skipped = current[j - 1]
            prior = previous[j - 1]
            matched = None if prior is None else (prior[0] + (a - b) ** 2, prior[1] + ((a, b),))
            if skipped is None:
                current.append(matched)
            elif matched is None or skipped[0] <= matched[0]:
                current.append(skipped)
            else:
                current.append(matched)
        previous = current
    result = previous[-1]
    assert result is not None
    return result[1]


def _mapped_stops(stops: tuple[Fraction, ...], anchors: tuple[tuple[Fraction, Fraction], ...]) -> tuple[Fraction, ...]:
    result: list[Fraction] = []
    index = 0
    for position in stops:
        while index + 1 < len(anchors) - 1 and position > anchors[index + 1][0]:
            index += 1
        start, end = anchors[index], anchors[index + 1]
        result.append(start[1] + (position - start[0]) * (end[1] - start[1]) / (end[0] - start[0]))
    return tuple(result)


def _subdivide(curve: FittedCurve, stops: tuple[Fraction, ...], common: tuple[Fraction, ...]) -> FittedCurve:
    segments: list[ExactCubic] = []
    corners: list[int] = []
    index = 0
    for start, end in zip(common, common[1:]):
        while index + 1 < len(stops) - 1 and start >= stops[index + 1]:
            index += 1
        if start == stops[index] and index in curve.corner_indices:
            corners.append(len(segments))
        width = stops[index + 1] - stops[index]
        segments.append(_slice(curve.segments[index], (start - stops[index]) / width, (end - stops[index]) / width))
    return FittedCurve(tuple(segments), curve.error_bound_squared, curve.closed, tuple(corners), common)


def correspond_splines(source: FittedCurve, destination: FittedCurve) -> tuple[FittedCurve, FittedCurve]:
    """Match two fitted cubic curves by exact subdivision.

    Open endpoint order is retained. Closed curves are aligned by winding and a
    finite search over destination segment seams. Corners are matched in order;
    unmatched corners remain at distinct parameters and may appear or disappear.
    Smooth spans use uniform segment parameters weighted by estimated span length.
    Non-corner joins must be C2 with respect to the supplied parameterisation.
    The returned curves describe exactly the original fitted geometry.

    This constructs a candidate, not a certified motion. Seam selection and
    corner matching are finite heuristics and need not minimise distortion.

    Args:
        source: Fitted source curve.
        destination: Fitted destination curve.

    Returns:
        Compatible source and destination with corresponding cubic segments.

    Raises:
        ValueError: If curves are incompatible or cannot be parameterised.
    """
    _check(source)
    _check(destination)
    if source.closed != destination.closed:
        raise ValueError("Both spline curves must be open or both closed.")
    if source.closed:
        # Establish the parameterisation before rotating through a smooth span.
        if source.corner_indices and source.parameter_stops is None:
            source = _rotate(source, source.corner_indices[0])
        if destination.corner_indices and destination.parameter_stops is None:
            destination = _rotate(destination, destination.corner_indices[0])
        source = FittedCurve(
            source.segments, source.error_bound_squared, True, source.corner_indices, _parameters(source)
        )
        destination = FittedCurve(
            destination.segments,
            destination.error_bound_squared,
            True,
            destination.corner_indices,
            _parameters(destination),
        )
        source_area, destination_area = _area(source), _area(destination)
        if not source_area or not destination_area:
            raise ValueError("Closed spline curves must have nonzero signed area.")
        if source_area * destination_area < 0:
            destination = _reverse(destination)
        if source.corner_indices:
            source = _rotate(source, source.corner_indices[0])
        destination = _seam(source, destination)
    source_stops, destination_stops = _parameters(source), _parameters(destination)
    source_corners = tuple(source_stops[i] for i in source.corner_indices if i)
    destination_corners = tuple(destination_stops[i] for i in destination.corner_indices if i)
    matches = _match_corners(source_corners, destination_corners)
    matched = tuple((a, b, (a + b) / 2) for a, b in matches)
    source_anchors = ((Fraction(0), Fraction(0)), *((a, u) for a, _, u in matched), (Fraction(1), Fraction(1)))
    destination_anchors = ((Fraction(0), Fraction(0)), *((b, u) for _, b, u in matched), (Fraction(1), Fraction(1)))
    source_mapped = _mapped_stops(source_stops, source_anchors)
    destination_mapped = _mapped_stops(destination_stops, destination_anchors)
    common = tuple(sorted(set(source_mapped) | set(destination_mapped)))
    return _subdivide(source, source_mapped, common), _subdivide(destination, destination_mapped, common)
