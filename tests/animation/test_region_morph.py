"""Tests for morphs of existing filled regions."""

import math

import bpy
import pytest
import svgpathtools as svgtools

from anima.animation.region_morph import RegionMorph
from anima.animation.smooth_region_morph import SmoothRegionMorph
from anima.latex.glyph_body import GlyphBody, MeshQuality
from anima.primitives.chains import CurveLoop
from anima.primitives.group import Group
from anima.primitives.lines import Segment
from anima.primitives.polytopes import Polygon, Rectangle
from anima.primitives.region import FilledRegion


def _region(points):
    boundary = CurveLoop(
        [Segment(a, b) for a, b in zip(points, points[1:] + points[:1])],
        width=0.1,
        create_joints=False,
    )
    boundary.set_color((0.2, 0.3, 0.4))
    fill = Polygon(points)
    fill.set_color((0.7, 0.5, 0.2))
    return FilledRegion(boundary, fill)


def _polygon_area(points):
    return abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))) / 2


def _holed_region(outer, holes):
    def path(ring):
        return "M " + " L ".join(f"{x},{-y}" for x, y in ring) + " Z"

    outline = svgtools.parse_path(" ".join(path(ring) for ring in (outer, *holes)))
    loops = tuple(CurveLoop.from_svg_path(subpath, width=0.1) for subpath in outline.continuous_subpaths())
    for loop in loops:
        loop.set_color((0.2, 0.3, 0.4))
    fill = GlyphBody(outline)
    fill.set_color((0.7, 0.5, 0.2))
    return FilledRegion(loops[0], fill, loops[1:])


def _square(cx, cy, radius):
    return [
        (cx - radius, cy - radius),
        (cx + radius, cy - radius),
        (cx + radius, cy + radius),
        (cx - radius, cy + radius),
    ]


def test_persistent_holes_follow_position_matching_and_seek():
    outer = _square(0, 0, 10)
    source = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    destination = _holed_region(outer, [_square(5, 0, 0.75), _square(-5, 0, 1)])
    effect = RegionMorph(source, destination)
    seen = {}
    for progress in (0, 0.5, 1, 0.25, 0.5):
        effect.apply(progress)
        mesh = effect.region.fill.object.data
        mesh.calc_loop_triangles()
        vertices = [tuple(vertex.co)[:2] for vertex in mesh.vertices]
        area = sum(_polygon_area([vertices[index] for index in triangle.vertices]) for triangle in mesh.loop_triangles)
        assert area == pytest.approx(393.75)
        snapshot = tuple(vertices)
        if progress in seen:
            assert snapshot == seen[progress]
        seen[progress] = snapshot
    effect.apply(1)
    first_hole = effect.region.holes[0].curves[0].object.data.splines[0]
    assert max(point.co.x for point in first_hole.bezier_points) == pytest.approx(-4)


def test_smooth_region_morph_preserves_holes_and_seeks_deterministically():
    outer = _square(0, 0, 10)
    source = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    destination = _holed_region(outer, [_square(5, 0, 0.75), _square(-5, 0, 1)])
    effect = SmoothRegionMorph(source, destination, max_turning_angle=math.radians(10))
    seen = {}
    for progress in (0, 0.5, 1, 0.25, 0.5):
        effect.apply(progress)
        mesh = effect.region.fill.object.data
        mesh.calc_loop_triangles()
        vertices = [tuple(vertex.co)[:2] for vertex in mesh.vertices]
        area = sum(_polygon_area([vertices[index] for index in triangle.vertices]) for triangle in mesh.loop_triangles)
        assert area == pytest.approx(393.75)
        rings = tuple(
            tuple(tuple(point.co)[:2] for point in loop.curves[0].object.data.splines[0].bezier_points[:-1])
            for loop in (effect.region.boundary, *effect.region.holes)
        )
        assert tuple(point for ring in rings for point in ring) == tuple(vertices)
        if progress in seen:
            assert tuple(vertices) == seen[progress]
        seen[progress] = tuple(vertices)


def test_smooth_region_rejects_crossing_holes_before_creating_output():
    outer = _square(0, 0, 10)
    region = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="certify"):
        SmoothRegionMorph(region, region, hole_mapping=(1, 0))
    assert len(bpy.data.objects) == before


def test_smooth_curved_region_uses_the_same_rounded_vertices_for_fill_and_outline():
    path = svgtools.parse_path(
        "M 2,0 C 2,-1.1 1.1,-2 0,-2 C -1.1,-2 -2,-1.1 -2,0 "
        "C -2,1.1 -1.1,2 0,2 C 1.1,2 2,1.1 2,0 Z "
        "M 0.5,0 C 0.5,-0.275 0.275,-0.5 0,-0.5 C -0.275,-0.5 -0.5,-0.275 -0.5,0 "
        "C -0.5,0.275 -0.275,0.5 0,0.5 C 0.275,0.5 0.5,0.275 0.5,0 Z"
    )

    def region(outline):
        loops = tuple(CurveLoop.from_svg_path(subpath, width=0.1) for subpath in outline.continuous_subpaths())
        fill = GlyphBody(outline, mesh_quality=MeshQuality(max_turning_angle=10))
        return FilledRegion(loops[0], fill, loops[1:])

    effect = SmoothRegionMorph(
        region(path),
        region(path.translated(2 + 1j)),
        tolerance=0.01,
        max_turning_angle=math.radians(10),
        input_max_turning_angle=math.radians(10),
    )
    effect.apply(0.5)
    rings = tuple(
        tuple(tuple(point.co)[:2] for point in loop.curves[0].object.data.splines[0].bezier_points[:-1])
        for loop in (effect.region.boundary, *effect.region.holes)
    )
    assert tuple(point for ring in rings for point in ring) == tuple(
        tuple(vertex.co)[:2] for vertex in effect.region.fill.object.data.vertices
    )
    assert len(rings[0]) > 12 and len(rings[1]) > 12


def test_ambiguous_hole_matching_requires_explicit_mapping():
    outer = _square(0, 0, 10)
    source = _holed_region(outer, [_square(-4, 0, 0.5), _square(4, 0, 0.75)])
    destination = _holed_region(outer, [_square(0, -4, 0.5), _square(0, 4, 0.75)])
    with pytest.raises(ValueError, match="ambiguous"):
        RegionMorph(source, destination)
    effect = RegionMorph(source, destination, hole_mapping=(0, 1))
    effect.apply(0.5)
    assert len(effect.region.holes) == 2


def test_rejects_holes_crossing_between_endpoints():
    outer = _square(0, 0, 10)
    source = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    destination = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="intersect|certify"):
        RegionMorph(source, destination, hole_mapping=(1, 0))
    assert len(bpy.data.objects) == before


def test_rejects_hole_crossing_concave_outer_boundary_between_endpoints():
    outer = [(-5, -5), (5, -5), (5, 5), (2, 5), (2, -2), (-2, -2), (-2, 5), (-5, 5)]
    source = _holed_region(outer, [_square(-3.5, 2, 0.5)])
    destination = _holed_region(outer, [_square(3.5, 2, 0.5)])
    with pytest.raises(ValueError, match="intersect|certify"):
        RegionMorph(source, destination)


@pytest.mark.parametrize("mapping", [(0, 0), (0,), (0, 2), (False, True)])
def test_rejects_invalid_hole_mappings(mapping):
    outer = _square(0, 0, 10)
    region = _holed_region(outer, [_square(-4, 0, 1), _square(4, 0, 0.75)])
    with pytest.raises(ValueError, match="hole_mapping"):
        RegionMorph(region, region, hole_mapping=mapping)


def test_rejects_unequal_holes_and_mismatched_hole_styles():
    outer = _square(0, 0, 10)
    region = _holed_region(outer, [_square(0, 0, 1)])
    with pytest.raises(ValueError, match="same number"):
        RegionMorph(region, _region(outer))
    destination = _holed_region(outer, [_square(0, 0, 1)])
    destination.holes[0].set_width(0.2)
    with pytest.raises(ValueError, match="outline styles"):
        RegionMorph(region, destination)


@pytest.mark.parametrize("morph_type", [RegionMorph, SmoothRegionMorph])
def test_holed_rounded_failure_does_not_change_any_output(morph_type):
    base = 100_000_000
    source = _holed_region(
        [(base, 0), (base + 32, 0), (base + 32, 32), (base, 32)],
        [[(base + 8, 8), (base + 24, 8), (base + 24, 24), (base + 8, 24)]],
    )
    destination = _holed_region(
        [(base + 8, 0), (base + 40, 0), (base + 40, 32), (base + 8, 32)],
        [[(base + 16, 8), (base + 32, 8), (base + 32, 24), (base + 16, 24)]],
    )
    effect = morph_type(source, destination)
    effect.apply(0)
    loops = (effect.region.boundary, *effect.region.holes)
    before = [[tuple(point.co) for point in loop.curves[0].object.data.splines[0].bezier_points] for loop in loops]
    before_fill = [tuple(vertex.co) for vertex in effect.region.fill.object.data.vertices]
    with pytest.raises(ValueError):
        effect.apply(0.5)
    assert [
        [tuple(point.co) for point in loop.curves[0].object.data.splines[0].bezier_points] for loop in loops
    ] == before
    assert [tuple(vertex.co) for vertex in effect.region.fill.object.data.vertices] == before_fill


def test_result_mesh_is_above_background_and_editable():
    import bmesh

    points = [(0, 0), (2, 0), (2, 2), (0, 2)]
    background = Rectangle(10, 10)
    background.layer = -1
    effect = RegionMorph(_region(points), _region(points))
    bpy.context.view_layer.update()
    fill = effect.region.fill.object
    outline = effect.region.boundary.object
    assert (
        background.object.matrix_world.translation.z
        < fill.matrix_world.translation.z
        < outline.matrix_world.translation.z
    )

    bpy.ops.object.select_all(action="DESELECT")
    fill.select_set(True)
    bpy.context.view_layer.objects.active = fill
    try:
        bpy.ops.object.mode_set(mode="EDIT")
        mesh = bmesh.from_edit_mesh(fill.data)
        assert len(mesh.faces) >= 2
        assert all(len(face.verts) == 3 for face in mesh.faces)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


def test_concave_filled_morph_has_matching_area_and_seeks_deterministically():
    source = _region([(0, 0), (4, 0), (4, 3), (2, 1), (0, 3)])
    destination = _region([(0, 1), (5, 1), (4, 4), (2, 2), (0, 4)])
    effect = RegionMorph(source, destination)
    assert effect.region.boundary is not source.boundary
    assert effect.region.fill is not source.fill
    assert source.boundary.parent is None and source.fill.parent is None
    assert effect.region.fill.color == pytest.approx(source.fill.color)
    assert effect.region.fill.object.data.materials[0] != source.fill.object.data.materials[0]
    seen = {}
    for progress in (0, 0.25, 0.5, 1, 0.75, 0.25):
        effect.apply(progress)
        spline = effect.region.boundary.curves[0].object.data.splines[0]
        boundary = [tuple(point.co)[:2] for point in spline.bezier_points[:-1]]
        mesh = effect.region.fill.object.data
        mesh.calc_loop_triangles()
        vertices = [tuple(vertex.co)[:2] for vertex in mesh.vertices]
        area = sum(_polygon_area([vertices[index] for index in triangle.vertices]) for triangle in mesh.loop_triangles)
        assert area == pytest.approx(_polygon_area(boundary), abs=1e-5)
        snapshot = (tuple(boundary), tuple(tuple(triangle.vertices) for triangle in mesh.loop_triangles))
        if progress in seen:
            assert snapshot == seen[progress]
        seen[progress] = snapshot


def test_rejects_mismatched_fill_and_outline_styles():
    points = [(0, 0), (2, 0), (2, 2), (0, 2)]
    source, destination = _region(points), _region(points)
    destination.fill.set_color((0.1, 0.1, 0.1))
    with pytest.raises(ValueError, match="fill styles"):
        RegionMorph(source, destination)

    destination = _region(points)
    destination.boundary.set_width(0.2)
    with pytest.raises(ValueError, match="outline styles"):
        RegionMorph(source, destination)

    destination = _region(points)
    destination.fill.set_material_properties(roughness=0.25)
    with pytest.raises(ValueError, match="fill styles"):
        RegionMorph(source, destination)


def test_parent_transforms_are_snapshotted_without_modifying_inputs():
    points = [(0, 0), (2, 0), (2, 2), (0, 2)]
    source, destination = _region(points), _region(points)
    source_parent = Group((source.boundary, source.fill))
    destination_parent = Group((destination.boundary, destination.fill))
    source_parent.set_location(x=3)
    destination_parent.set_location(x=7)
    effect = RegionMorph(source, destination)
    source_parent.set_location(x=30)
    destination_parent.set_location(x=70)
    effect.apply(0.5)
    xs = [vertex.co.x for vertex in effect.region.fill.object.data.vertices]
    assert min(xs) == pytest.approx(5)
    assert max(xs) == pytest.approx(7)
    assert source.boundary.parent is source_parent and source.fill.parent is source_parent


def test_curved_outline_with_an_existing_matching_mesh():
    paths = [
        svgtools.parse_path(
            "M 2,0 C 2,1.1 1.1,2 0,2 C -1.1,2 -2,1.1 -2,0 C -2,-1.1 -1.1,-2 0,-2 C 1.1,-2 2,-1.1 2,0 Z"
        ),
        svgtools.parse_path(
            "M 3,0 C 3,0.55 1.65,1 0,1 C -1.65,1 -3,0.55 -3,0 C -3,-0.55 -1.65,-1 0,-1 C 1.65,-1 3,-0.55 3,0 Z"
        ),
    ]
    regions = [
        FilledRegion(CurveLoop.from_svg_path(path), GlyphBody(path, mesh_quality=MeshQuality(max_turning_angle=20)))
        for path in paths
    ]
    effect = RegionMorph(*regions, max_turning_angle=math.radians(20))
    for progress in (0, 0.5, 1, 0.25):
        effect.apply(progress)
        assert len(effect.region.fill.object.data.polygons) > 0


def test_rounded_intermediate_failure_leaves_the_result_unchanged():
    base = 100_000_000
    source = _region([(base, 0), (base + 16, 0), (base + 16, 16), (base, 16)])
    destination = _region([(base + 8, 0), (base + 24, 0), (base + 24, 16), (base + 8, 16)])
    effect = RegionMorph(source, destination)
    effect.apply(0)
    boundary = effect.region.boundary.curves[0].object.data.splines[0]
    before_boundary = [tuple(point.co) for point in boundary.bezier_points]
    before_fill = [tuple(vertex.co) for vertex in effect.region.fill.object.data.vertices]
    with pytest.raises(ValueError, match="distinct vertices|zero-length"):
        effect.apply(0.5)
    assert [tuple(point.co) for point in boundary.bezier_points] == before_boundary
    assert [tuple(vertex.co) for vertex in effect.region.fill.object.data.vertices] == before_fill
    effect.apply(1)


def test_rejects_fill_not_matching_its_outline_before_creating_result():
    points = [(0, 0), (2, 0), (2, 2), (0, 2)]
    source, destination = _region(points), _region(points)
    destination.fill.set_location(x=1)
    before = len(bpy.data.objects)
    with pytest.raises(ValueError, match="does not match"):
        RegionMorph(source, destination)
    assert len(bpy.data.objects) == before
