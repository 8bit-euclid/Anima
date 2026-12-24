"""Morph existing filled regions with persistent holes."""

from __future__ import annotations

import math
from datetime import timedelta
from fractions import Fraction
from itertools import permutations

import bpy

from anima.animation.curve_morph import CurveMorph, _curve_route, _sample, _source_style
from anima.animation.effects import Effect
from anima.globals.general import Vector
from anima.materials.solid_style import solid_material_style
from anima.primitives.chains import CurveLoop
from anima.primitives.group import Group
from anima.primitives.mesh import Mesh
from anima.primitives.region import FilledRegion
from anima.utils.polyline_morph import Point, certify_disjoint_morph
from anima.utils.region_geometry import Face, triangulate_region, validate_region_mesh


def _fill_material(fill: Mesh) -> bpy.types.Material | None:
    if not isinstance(fill, Mesh) or fill.object.type != "MESH":
        raise TypeError("A filled region needs an existing mesh.")
    if fill.children or fill.object.modifiers or fill.object.data.shape_keys or fill._texture_set is not None:
        raise ValueError("Filled meshes with children, modifiers, shape keys or textures are not supported.")
    materials = fill.object.data.materials
    if len(materials) > 1:
        raise ValueError("Filled meshes with multiple materials are not supported.")
    material = materials[0] if materials else None
    solid_material_style(material)
    return material


def _validate_fill(fill: Mesh, boundary: tuple[Point, ...], holes: tuple[tuple[Point, ...], ...]) -> None:
    matrix = fill.object.matrix_world
    if any(not math.isfinite(float(value)) for row in matrix for value in row):
        raise ValueError("Filled-mesh transforms must be finite.")
    coordinates = [matrix @ vertex.co for vertex in fill.object.data.vertices]
    if not coordinates or any(not all(math.isfinite(value) for value in point) for point in coordinates):
        raise ValueError("Filled meshes must have finite vertices.")
    if any(point.z != coordinates[0].z for point in coordinates):
        raise ValueError("Filled meshes must lie in a plane parallel to the world XY plane.")
    points = tuple((float(point.x), float(point.y)) for point in coordinates)
    fill.object.data.calc_loop_triangles()
    faces: tuple[Face, ...] = tuple(
        (int(triangle.vertices[0]), int(triangle.vertices[1]), int(triangle.vertices[2]))
        for triangle in fill.object.data.loop_triangles
    )

    def rounded(ring: tuple[Point, ...]) -> tuple[Point, ...]:
        return tuple((float(point.x), float(point.y)) for point in (Vector((x, y, 0.0)) for x, y in ring))

    validate_region_mesh(points, faces, rounded(boundary), tuple(rounded(hole) for hole in holes))


def _relative_centre(ring: tuple[Point, ...], outer: tuple[Point, ...]) -> tuple[Fraction, Fraction]:
    def centre(points: tuple[Point, ...], axis: int) -> Fraction:
        values = [Fraction.from_float(point[axis]) for point in points]
        return (min(values) + max(values)) / 2

    return centre(ring, 0) - centre(outer, 0), centre(ring, 1) - centre(outer, 1)


def _match_holes(
    source: tuple[tuple[Point, ...], ...],
    destination: tuple[tuple[Point, ...], ...],
    mapping: tuple[int, ...] | None,
) -> tuple[int, ...]:
    count = len(source) - 1
    if mapping is not None:
        if (
            len(mapping) != count
            or any(type(index) is not int for index in mapping)
            or set(mapping) != set(range(count))
        ):
            raise ValueError("hole_mapping must be a permutation of destination hole indices.")
        return mapping
    source_centres = [_relative_centre(ring, source[0]) for ring in source[1:]]
    destination_centres = [_relative_centre(ring, destination[0]) for ring in destination[1:]]
    ranked = sorted(
        (
            sum(
                sum((a - b) ** 2 for a, b in zip(source_centres[i], destination_centres[j]))
                for i, j in enumerate(order)
            ),
            order,
        )
        for order in permutations(range(count))
    )
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        raise ValueError("Hole matching is ambiguous; supply hole_mapping.")
    return ranked[0][1]


class RegionMorph(Effect):
    """Morph matching-style filled regions with the same number of holes.

    The independent result is available as ``region`` and its containing group
    as ``target``. The boundary route is certified continuously; the fill is
    retriangulated and validated for each evaluated progress value.
    """

    target: Group

    def __init__(
        self,
        source: FilledRegion,
        destination: FilledRegion,
        *,
        max_turning_angle: float = math.radians(2.0),
        hole_mapping: tuple[int, ...] | None = None,
        name: str = "RegionMorph",
    ) -> None:
        """Create a filled-region morph from existing outlines and meshes.

        Args:
            source: Source outline and fill.
            destination: Destination outline and fill.
            max_turning_angle: Maximum input segment turning angle, in radians.
            hole_mapping: Destination hole index for each source hole, or None for automatic matching.
            name: Name of the independent result group.

        Raises:
            TypeError: If a region or one of its components has the wrong type.
            ValueError: If a region, its styling, or the morph cannot be validated.
            RuntimeError: If the boundary morph does not produce a closed loop.
        """
        if not isinstance(source, FilledRegion) or not isinstance(destination, FilledRegion):
            raise TypeError("Region morphs require two FilledRegion inputs.")
        if not isinstance(source.boundary, CurveLoop) or not isinstance(destination.boundary, CurveLoop):
            raise TypeError("Filled regions require closed CurveLoop boundaries.")
        if len(source.holes) != len(destination.holes):
            raise ValueError("Both regions must have the same number of holes.")
        if any(not isinstance(hole, CurveLoop) for hole in (*source.holes, *destination.holes)):
            raise TypeError("Hole boundaries must be closed CurveLoops.")
        if not math.isfinite(max_turning_angle) or not 0.0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        bpy.context.view_layer.update()
        source_samples = [_sample(loop, max_turning_angle, closed=True) for loop in (source.boundary, *source.holes)]
        destination_samples = [
            _sample(loop, max_turning_angle, closed=True) for loop in (destination.boundary, *destination.holes)
        ]
        source_points = tuple(points for points, _ in source_samples)
        destination_points = tuple(points for points, _ in destination_samples)
        source_style = _source_style(source_samples[0][1])
        outline_style = (*source_style[:2], solid_material_style(source_style[2]))
        for _, leaves in (*source_samples, *destination_samples):
            style = _source_style(leaves)
            if (*style[:2], solid_material_style(style[2])) != outline_style:
                raise ValueError("Source and destination outline styles must match.")
        source_fill_material = _fill_material(source.fill)
        destination_fill_material = _fill_material(destination.fill)
        if solid_material_style(source_fill_material) != solid_material_style(destination_fill_material):
            raise ValueError("Source and destination fill styles must match.")
        _validate_fill(source.fill, source_points[0], source_points[1:])
        _validate_fill(destination.fill, destination_points[0], destination_points[1:])

        order = _match_holes(source_points, destination_points, hole_mapping)
        paired = (destination_points[0], *(destination_points[index + 1] for index in order))
        routes = [_curve_route(a, b, closed=True) for a, b in zip(source_points, paired)]
        steps = max(len(route) for route in routes)
        routes = [route + (route[-1],) * (steps - len(route)) for route in routes]
        for first in range(len(routes)):
            for second in range(first + 1, len(routes)):
                for step in range(steps - 1):
                    certify_disjoint_morph(
                        routes[first][step],
                        routes[first][step + 1],
                        routes[second][step],
                        routes[second][step + 1],
                    )

        rings = tuple(tuple(Vector((x, y, 0.0)) for x, y in route[0]) for route in routes)
        coordinates = tuple(tuple((float(point.x), float(point.y)) for point in ring) for ring in rings)
        faces = triangulate_region(coordinates[0], coordinates[1:])
        points = tuple(point for ring in rings for point in ring)
        self._outlines = [
            CurveMorph._from_route(route, source_style, closed=True, name=f"{name}_outline_{index}")
            for index, route in enumerate(routes)
        ]
        fill = Mesh(name=f"{name}_fill")
        fill.set_mesh(points, faces)
        if source_fill_material is not None:
            fill.object.data.materials.append(source_fill_material.copy())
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
        """Invalidate both the region and its boundary effect."""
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
