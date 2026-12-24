"""Opt-in smooth-curve morphs using certified spline motion."""

from __future__ import annotations

import math
from datetime import timedelta

import bpy

from anima.animation.curve_morph import CurveMorph, _control_segments, _source_style
from anima.animation.effects import Effect
from anima.globals.general import Vector
from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveLoop
from anima.primitives.curves import Curve
from anima.utils.polyline_morph import Point
from anima.utils.polyline_routes import Route
from anima.utils.region_geometry import _certify_edges
from anima.utils.smooth_curve_fit import DEFAULT_TOLERANCE, FittedCurve, fit_curve
from anima.utils.spline_correspondence import correspond_splines
from anima.utils.spline_motion import certify_spline_motion
from anima.utils.spline_tessellation import tessellate_spline_motion


def _match_curves(
    source: Curve, destination: Curve, tolerance: float
) -> tuple[FittedCurve, FittedCurve, list[BezierSpline]]:
    closed = isinstance(source, CurveLoop)
    if closed != isinstance(destination, CurveLoop):
        raise ValueError("Both curves must have the same closure.")
    source_segments, leaves = _control_segments(source, closed=closed)
    destination_segments, _ = _control_segments(destination, closed=closed)
    first = fit_curve(source_segments, closed=closed, tolerance=tolerance / 2)
    second = fit_curve(destination_segments, closed=closed, tolerance=tolerance / 2)
    matched = correspond_splines(first, second)
    return matched[0], matched[1], leaves


def _route(first: FittedCurve, second: FittedCurve) -> Route:
    def points(curve: FittedCurve) -> tuple[Point, ...]:
        anchors = tuple(cubic[0] for cubic in curve.segments)
        if not curve.closed:
            anchors += (curve.segments[-1][-1],)
        try:
            vectors = tuple(Vector((float(point[0]), float(point[1]), 0.0)) for point in anchors)
        except OverflowError as error:
            raise ValueError("Spline coordinates exceed Blender's numerical range.") from error
        if any(not math.isfinite(float(value)) for vector in vectors for value in vector):
            raise ValueError("Spline coordinates exceed Blender's numerical range.")
        return tuple((float(vector.x), float(vector.y)) for vector in vectors)

    return points(first), points(second)


def _validate_points(points: tuple[Point, ...], *, closed: bool) -> None:
    count = len(points)
    if count < (3 if closed else 2):
        raise ValueError("A rendered curve has too few vertices.")
    edges = {(min(i, (i + 1) % count), max(i, (i + 1) % count)) for i in range(count if closed else count - 1)}
    _certify_edges(points, edges)


class SmoothCurveMorph(Effect):
    """Experimental smooth morph for two open curves or two closed loops.

    The independent ``target`` is a fixed tessellation of the certified cubic
    motion. Blender's rounded coordinates are not part of the certificate.
    """

    target: Curve

    def __init__(
        self,
        source: Curve,
        destination: Curve,
        *,
        tolerance: float = DEFAULT_TOLERANCE,
        max_turning_angle: float = math.radians(2),
        name: str = "SmoothCurveMorph",
    ) -> None:
        """Create a certified smooth curve motion and its independent output.

        Args:
            source: Supported open curve or closed loop.
            destination: Supported curve with matching closure.
            tolerance: Combined endpoint fitting and tessellation bound in world units.
            max_turning_angle: Maximum smooth polyline turning angle in radians.
            name: Name of the result.

        Raises:
            TypeError: If a curve type is unsupported.
            ValueError: If fitting, certification or tessellation is invalid or inconclusive.
        """
        if not math.isfinite(tolerance) or tolerance <= 0 or tolerance / 2 == 0:
            raise ValueError("The smooth morph tolerance must be positive and finite.")
        if not math.isfinite(max_turning_angle) or not 0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        bpy.context.view_layer.update()
        first, second, leaves = _match_curves(source, destination, tolerance)
        style = _source_style(leaves)
        certify_spline_motion((first,), (second,))
        first, second = tessellate_spline_motion(
            first, second, tolerance=tolerance / 2, max_turning_angle=max_turning_angle
        )
        route = _route(first, second)
        for points in route:
            _validate_points(points, closed=first.closed)
        self._outline = CurveMorph._from_route(route, style, closed=first.closed, name=name)
        super().__init__(self._outline.target)

    def invalidate(self) -> None:
        """Invalidate the effect and its output curve."""
        super().invalidate()
        self._outline.invalidate()

    def _apply(self, progress: float, elapsed: timedelta | None) -> None:
        points = self._outline._points_at_progress(progress)
        _validate_points(tuple((float(point.x), float(point.y)) for point in points), closed=self._outline._closed)
        self._outline.apply(progress, elapsed)
