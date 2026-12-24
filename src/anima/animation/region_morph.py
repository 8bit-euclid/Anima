"""Morph existing single-contour filled regions."""

from __future__ import annotations

import math
from datetime import timedelta

import bpy

from anima.animation.curve_morph import CurveMorph, _sample, _source_style
from anima.animation.effects import Effect
from anima.globals.general import Vector
from anima.materials.solid_style import solid_material_style
from anima.primitives.chains import CurveLoop
from anima.primitives.group import Group
from anima.primitives.mesh import Mesh
from anima.primitives.region import FilledRegion
from anima.utils.polyline_morph import Point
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


def _validate_fill(fill: Mesh, boundary: tuple[Point, ...]) -> None:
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
    rounded = tuple((float(point.x), float(point.y)) for point in (Vector((x, y, 0.0)) for x, y in boundary))
    validate_region_mesh(points, faces, rounded)


class RegionMorph(Effect):
    """Morph two matching-style filled regions with one simple boundary each.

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
        name: str = "RegionMorph",
    ) -> None:
        """Create a filled-region morph from existing outlines and meshes.

        Args:
            source: Source outline and fill.
            destination: Destination outline and fill.
            max_turning_angle: Maximum input segment turning angle, in radians.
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
        if not math.isfinite(max_turning_angle) or not 0.0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        bpy.context.view_layer.update()
        source_points, source_leaves = _sample(source.boundary, max_turning_angle, closed=True)
        destination_points, destination_leaves = _sample(destination.boundary, max_turning_angle, closed=True)
        source_width, source_bias, source_material = _source_style(source_leaves)
        destination_width, destination_bias, destination_material = _source_style(destination_leaves)
        if (source_width, source_bias) != (destination_width, destination_bias) or solid_material_style(
            source_material
        ) != solid_material_style(destination_material):
            raise ValueError("Source and destination outline styles must match.")
        source_fill_material = _fill_material(source.fill)
        destination_fill_material = _fill_material(destination.fill)
        if solid_material_style(source_fill_material) != solid_material_style(destination_fill_material):
            raise ValueError("Source and destination fill styles must match.")
        _validate_fill(source.fill, source_points)
        _validate_fill(destination.fill, destination_points)

        self._outline = CurveMorph._from_samples(
            source_points,
            destination_points,
            (source_width, source_bias, source_material),
            closed=True,
            name=name,
        )
        points = self._outline._points_at_progress(0.0)
        faces = triangulate_region(tuple((float(point.x), float(point.y)) for point in points))
        fill = Mesh(name=f"{name}_fill")
        fill.set_mesh(points, faces)
        if source_fill_material is not None:
            fill.object.data.materials.append(source_fill_material.copy())
        boundary = self._outline.target
        if not isinstance(boundary, CurveLoop):
            raise RuntimeError("The region boundary morph did not create a closed loop.")
        boundary.layer = 1
        self.region = FilledRegion(boundary, fill)
        super().__init__(Group((fill, self.region.boundary), name=name))

    def invalidate(self) -> None:
        """Invalidate both the region and its boundary effect."""
        super().invalidate()
        self._outline.invalidate()

    def _apply(self, progress: float, elapsed: timedelta | None) -> None:
        points = self._outline._points_at_progress(progress)
        faces = triangulate_region(tuple((float(point.x), float(point.y)) for point in points))
        self._outline.apply(progress, elapsed)
        self.region.fill.update_mesh(points, faces)
