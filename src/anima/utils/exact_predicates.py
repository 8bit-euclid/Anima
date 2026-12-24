"""Exact planar predicates for integer and rational coordinates."""

from fractions import Fraction
from typing import overload

type _Point = tuple[int, int] | tuple[Fraction, Fraction]


@overload
def orientation(a: tuple[int, int], b: tuple[int, int], c: tuple[int, int]) -> int: ...


@overload
def orientation(
    a: tuple[Fraction, Fraction], b: tuple[Fraction, Fraction], c: tuple[Fraction, Fraction]
) -> Fraction: ...


@overload
def orientation(a: _Point, b: _Point, c: _Point) -> int | Fraction: ...


def orientation(a: _Point, b: _Point, c: _Point) -> int | Fraction:
    """Return the signed cross product of three exact points."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _within_segment_bounds(a: _Point, b: _Point, point: _Point) -> bool:
    return min(a[0], b[0]) <= point[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= point[1] <= max(a[1], b[1])


def segments_intersect(a: _Point, b: _Point, c: _Point, d: _Point) -> bool:
    """Return whether two closed segments intersect, including touches."""
    ab_c, ab_d = orientation(a, b, c), orientation(a, b, d)
    if (ab_c > 0 and ab_d > 0) or (ab_c < 0 and ab_d < 0):
        return False
    cd_a, cd_b = orientation(c, d, a), orientation(c, d, b)
    return (
        (ab_c * ab_d < 0 and cd_a * cd_b < 0)
        or (ab_c == 0 and _within_segment_bounds(a, b, c))
        or (ab_d == 0 and _within_segment_bounds(a, b, d))
        or (cd_a == 0 and _within_segment_bounds(c, d, a))
        or (cd_b == 0 and _within_segment_bounds(c, d, b))
    )
