"""Opt-in smooth morphs for filled regions with persistent holes."""

from __future__ import annotations

import math
from datetime import timedelta
from fractions import Fraction

import bpy

from anima.animation.curve_morph import CurveMorph, _sample, _source_style
from anima.animation.effects import Effect
from anima.animation.region_morph import _fill_material, _match_holes, _validate_fill
from anima.animation.smooth_curve_morph import _match_curves, _route
from anima.globals.general import Vector
from anima.materials.solid_style import solid_material_style
from anima.primitives.chains import CurveLoop
from anima.primitives.group import Group
from anima.primitives.mesh import Mesh
from anima.primitives.region import FilledRegion
from anima.utils.region_geometry import triangulate_region, validate_contours
from anima.utils.smooth_curve_fit import DEFAULT_TOLERANCE, ExactCubic, ExactPoint, FittedCurve, _split
from anima.utils.spline_motion import certify_spline_motion
from anima.utils.spline_tessellation import tessellate_spline_motion


def _rounded_line(a: ExactPoint, b: ExactPoint) -> ExactCubic:
    return (
        a,
        ((2 * a[0] + b[0]) / 3, (2 * a[1] + b[1]) / 3),
        ((a[0] + 2 * b[0]) / 3, (a[1] + 2 * b[1]) / 3),
        b,
    )


def _containment(curves: tuple[FittedCurve, ...]) -> None:
    """Prove fitted containment by deforming to a validated rounded polygon."""
    last_error: ValueError | None = None
    for _ in range(4):
        try:
            rings = tuple(_route(curve, curve)[0] for curve in curves)
            validate_contours(rings[0], rings[1:])
            linear: list[FittedCurve] = []
            for curve, ring in zip(curves, rings):
                points = tuple((Fraction.from_float(x), Fraction.from_float(y)) for x, y in ring)
                segments = tuple(_rounded_line(a, b) for a, b in zip(points, points[1:] + points[:1]))
                linear.append(FittedCurve(segments, curve.error_bound_squared, True, ()))
            certify_spline_motion(curves, linear)
            return
        except ValueError as error:
            last_error = error
        curves = tuple(
            FittedCurve(
                tuple(piece for segment in curve.segments for piece in _split(segment, Fraction(1, 2))),
                curve.error_bound_squared,
                True,
                (),
            )
            for curve in curves
        )
    raise ValueError("Could not certify fitted-region containment.") from last_error


class SmoothRegionMorph(Effect):
    """Experimental smooth morph for filled regions with persistent holes."""

    target: Group

    def __init__(
        self,
        source: FilledRegion,
        destination: FilledRegion,
        *,
        tolerance: float = DEFAULT_TOLERANCE,
        max_turning_angle: float = math.radians(2),
        input_max_turning_angle: float = math.radians(2),
        hole_mapping: tuple[int, ...] | None = None,
        name: str = "SmoothRegionMorph",
    ) -> None:
        """Create a certified smooth motion and a validated rounded fill.

        Args:
            source: Source outline and mesh.
            destination: Destination outline and mesh.
            tolerance: Combined endpoint fitting and tessellation bound in world units.
            max_turning_angle: Maximum smooth output turning angle in radians.
            input_max_turning_angle: Sampling angle used to validate the input meshes.
            hole_mapping: Destination hole index for each source hole, or None to match automatically.
            name: Name of the independent result group.

        Raises:
            TypeError: If a region or one of its components has the wrong type.
            ValueError: If inputs, fitting, certification or rounded meshes cannot be validated.
            RuntimeError: If an output outline is not a closed loop.
        """
        if not isinstance(source, FilledRegion) or not isinstance(destination, FilledRegion):
            raise TypeError("Region morphs require two FilledRegion inputs.")
        if not isinstance(source.boundary, CurveLoop) or not isinstance(destination.boundary, CurveLoop):
            raise TypeError("Filled regions require closed CurveLoop boundaries.")
        if len(source.holes) != len(destination.holes):
            raise ValueError("Both regions must have the same number of holes.")
        if any(not isinstance(hole, CurveLoop) for hole in (*source.holes, *destination.holes)):
            raise TypeError("Hole boundaries must be closed CurveLoops.")
        if not math.isfinite(tolerance) or tolerance <= 0 or tolerance / 2 == 0:
            raise ValueError("The smooth morph tolerance must be positive and finite.")
        if not math.isfinite(max_turning_angle) or not 0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        if not math.isfinite(input_max_turning_angle) or not 0 < input_max_turning_angle < math.pi:
            raise ValueError("input_max_turning_angle must be finite and between 0 and pi.")
        bpy.context.view_layer.update()
        source_loops = (source.boundary, *source.holes)
        destination_loops = (destination.boundary, *destination.holes)
        source_samples = tuple(_sample(loop, input_max_turning_angle, closed=True) for loop in source_loops)
        destination_samples = tuple(_sample(loop, input_max_turning_angle, closed=True) for loop in destination_loops)
        source_points = tuple(points for points, _ in source_samples)
        destination_points = tuple(points for points, _ in destination_samples)
        style = _source_style(source_samples[0][1])
        outline_style = (*style[:2], solid_material_style(style[2]))
        for _, leaves in (*source_samples, *destination_samples):
            current = _source_style(leaves)
            if (*current[:2], solid_material_style(current[2])) != outline_style:
                raise ValueError("Source and destination outline styles must match.")
        source_material = _fill_material(source.fill)
        destination_material = _fill_material(destination.fill)
        if solid_material_style(source_material) != solid_material_style(destination_material):
            raise ValueError("Source and destination fill styles must match.")
        _validate_fill(source.fill, source_points[0], source_points[1:])
        _validate_fill(destination.fill, destination_points[0], destination_points[1:])
        order = _match_holes(source_points, destination_points, hole_mapping)
        paired = (destination_loops[0], *(destination_loops[index + 1] for index in order))
        matched = tuple(_match_curves(a, b, tolerance)[:2] for a, b in zip(source_loops, paired))
        first = tuple(pair[0] for pair in matched)
        second = tuple(pair[1] for pair in matched)
        certify_spline_motion(first, second)
        _containment(first)
        subdivided = tuple(
            tessellate_spline_motion(a, b, tolerance=tolerance / 2, max_turning_angle=max_turning_angle)
            for a, b in matched
        )
        routes = tuple(_route(a, b) for a, b in subdivided)
        source_rings = tuple(route[0] for route in routes)
        destination_rings = tuple(route[1] for route in routes)
        faces = triangulate_region(source_rings[0], source_rings[1:])
        triangulate_region(destination_rings[0], destination_rings[1:])
        points = tuple(Vector((x, y, 0.0)) for ring in source_rings for x, y in ring)
        self._outlines = [
            CurveMorph._from_route(route, style, closed=True, name=f"{name}_outline_{index}")
            for index, route in enumerate(routes)
        ]
        fill = Mesh(name=f"{name}_fill")
        fill.set_mesh(points, faces)
        if source_material is not None:
            fill.object.data.materials.append(source_material.copy())
        boundaries: list[CurveLoop] = []
        for outline in self._outlines:
            boundary = outline.target
            if not isinstance(boundary, CurveLoop):
                raise RuntimeError("The region boundary morph did not create a closed loop.")
            boundary.layer = 1
            boundaries.append(boundary)
        self.region = FilledRegion(boundaries[0], fill, tuple(boundaries[1:]))
        super().__init__(Group((fill, *boundaries), name=name))

    def invalidate(self) -> None:
        """Invalidate the region and its output boundaries."""
        super().invalidate()
        for outline in self._outlines:
            outline.invalidate()

    def _apply(self, progress: float, elapsed: timedelta | None) -> None:
        rings = tuple(outline._points_at_progress(progress) for outline in self._outlines)
        coordinates = tuple(tuple((float(point.x), float(point.y)) for point in ring) for ring in rings)
        faces = triangulate_region(coordinates[0], coordinates[1:])
        points = tuple(point for ring in rings for point in ring)
        for outline in self._outlines:
            outline.apply(progress, elapsed)
        self.region.fill.update_mesh(points, faces)
