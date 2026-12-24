"""Tests for single-contour mesh validation and triangulation."""

import random
from fractions import Fraction

import pytest

from anima.utils.exact_predicates import orientation, segments_intersect
from anima.utils.region_geometry import triangulate_region, validate_contours, validate_region_mesh


def test_exact_predicates_match_rational_line_intersections():
    random_source = random.Random(1729)
    for denominator in (1, 7):
        for _ in range(250):
            points = tuple(
                tuple(
                    (value if denominator == 1 else Fraction(value, denominator))
                    for value in (10**18 + random_source.randint(-1000, 1000) for _ in range(2))
                )
                for _ in range(4)
            )
            a, b, c, d = points
            ra, rb, rc, rd = (tuple(Fraction(value) for value in point) for point in points)
            expected_orientation = (
                ra[0] * rb[1] + rb[0] * rc[1] + rc[0] * ra[1] - ra[1] * rb[0] - rb[1] * rc[0] - rc[1] * ra[0]
            )
            assert orientation(a, b, c) == expected_orientation
            dx1, dy1 = rb[0] - ra[0], rb[1] - ra[1]
            dx2, dy2 = rd[0] - rc[0], rd[1] - rc[1]
            determinant = dx1 * dy2 - dy1 * dx2
            if determinant:
                dx, dy = rc[0] - ra[0], rc[1] - ra[1]
                t = (dx * dy2 - dy * dx2) / determinant
                u = (dx * dy1 - dy * dx1) / determinant
                assert segments_intersect(a, b, c, d) == (0 <= t <= 1 and 0 <= u <= 1)


@pytest.mark.parametrize(
    ("a", "b", "c", "d", "expected"),
    [
        ((0, 0), (4, 0), (2, 0), (6, 0), True),
        ((0, 0), (4, 0), (4, 0), (6, 0), True),
        ((0, 0), (4, 0), (5, 0), (6, 0), False),
        ((1, 1), (1, 1), (0, 0), (2, 2), True),
        ((1, 2), (1, 2), (0, 0), (2, 2), False),
    ],
)
@pytest.mark.parametrize("denominator", [None, 7])
def test_exact_segment_intersection_includes_degeneracies(a, b, c, d, expected, denominator):
    points = (a, b, c, d)
    if denominator is not None:
        points = tuple(tuple(Fraction(value, denominator) for value in point) for point in points)
    assert segments_intersect(*points) is expected


def test_triangulates_concave_boundary_with_collinear_points():
    boundary = ((0.0, 0.0), (1.0, 0.0), (3.0, 0.0), (3.0, 2.0), (1.0, 1.0), (0.0, 2.0))
    faces = triangulate_region(boundary)
    validate_region_mesh(boundary, faces, boundary)
    area = sum(
        abs(
            (boundary[b][0] - boundary[a][0]) * (boundary[c][1] - boundary[a][1])
            - (boundary[b][1] - boundary[a][1]) * (boundary[c][0] - boundary[a][0])
        )
        / 2
        for a, b, c in faces
    )
    assert area == pytest.approx(4.5)


def test_accepts_mesh_with_interior_vertex_and_subdivided_outline():
    boundary = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    points = (*boundary, (1.0, 1.0))
    validate_region_mesh(points, ((0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)), boundary)
    validate_region_mesh(boundary, ((0, 1, 2), (0, 2, 3)), (boundary[0], (1.0, 0.0), *boundary[1:]))


def test_triangulates_when_float_area_underflows():
    boundary = ((0.0, 0.0), (1e-200, 0.0), (1e-200, 1e-200), (0.0, 1e-200))
    faces = triangulate_region(boundary)
    assert len(faces) == 2
    validate_region_mesh(boundary, faces, boundary)


def test_rejects_fill_with_a_hole():
    points = (
        (0.0, 0.0),
        (4.0, 0.0),
        (4.0, 4.0),
        (0.0, 4.0),
        (1.0, 1.0),
        (3.0, 1.0),
        (3.0, 3.0),
        (1.0, 3.0),
    )
    faces = ((0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))
    with pytest.raises(ValueError, match="boundary|holes"):
        validate_region_mesh(points, faces, points[:4])
    validate_region_mesh(points, faces, points[:4], (points[4:],))
    assert len(triangulate_region(points[:4], (points[4:],))) == 8


def test_triangulates_aligned_holes_without_overlapping_triangles():
    outer = ((-10.0, -10.0), (10.0, -10.0), (10.0, 10.0), (-10.0, 10.0))
    holes = (
        ((-5.0, -1.0), (-3.0, -1.0), (-3.0, 1.0), (-5.0, 1.0)),
        ((3.0, -1.0), (5.0, -1.0), (5.0, 1.0), (3.0, 1.0)),
    )
    points = outer + holes[0] + holes[1]
    validate_region_mesh(points, triangulate_region(outer, holes), outer, holes)


@pytest.mark.parametrize("reverse", [False, True])
def test_triangulates_concave_boundary_with_a_hole_in_either_winding(reverse):
    outer = ((0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (4.0, 6.0), (4.0, 2.0), (2.0, 2.0), (2.0, 6.0), (0.0, 6.0))
    hole = ((0.5, 3.0), (1.5, 3.0), (1.5, 4.0), (0.5, 4.0))
    if reverse:
        outer, hole = tuple(reversed(outer)), tuple(reversed(hole))
    faces = triangulate_region(outer, (hole,))
    validate_region_mesh(outer + hole, faces, outer, (hole,))
    with pytest.raises(ValueError, match="boundary"):
        validate_region_mesh(outer + hole, faces, outer)


@pytest.mark.parametrize(
    "holes",
    [
        (((4.0, 1.0), (5.0, 1.0), (5.0, 2.0), (4.0, 2.0)),),
        (((3.0, 1.0), (4.0, 1.0), (4.0, 2.0), (3.0, 2.0)),),
        (
            ((0.5, 0.5), (3.0, 0.5), (3.0, 3.0), (0.5, 3.0)),
            ((1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0)),
        ),
    ],
)
def test_rejects_holes_outside_touching_or_nested(holes):
    outer = ((0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0))
    with pytest.raises(ValueError):
        validate_contours(outer, holes)


def test_rejects_mismatched_or_overlapping_fill():
    square = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    with pytest.raises(ValueError, match="does not match"):
        validate_region_mesh(square, ((0, 1, 2),), square)
    with pytest.raises(ValueError, match="overlap|intersect|non-manifold"):
        validate_region_mesh(square, ((0, 1, 2), (0, 1, 3)), square)


def test_rejects_boundary_that_backtracks_along_an_edge():
    boundary = ((0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (3.0, 0.0), (3.0, 3.0), (0.0, 3.0))
    with pytest.raises(ValueError, match="overlap|intersect"):
        triangulate_region(boundary)


@pytest.mark.parametrize(
    "boundary",
    [
        ((0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (1.0, 4.0), (1.0, -1.0), (0.0, -1.0)),
        ((0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (2.0, 0.0), (0.0, 4.0)),
    ],
)
def test_rejects_crossing_or_touching_edges_with_overlapping_bounding_boxes(boundary):
    with pytest.raises(ValueError, match="intersect"):
        validate_contours(boundary)


def test_rejects_disconnected_nonoverlapping_triangles():
    boundary = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    points = ((1.0, 1.0), (3.0, 1.0), (2.0, 3.0), (7.0, 7.0), (9.0, 7.0), (8.0, 9.0))
    with pytest.raises(ValueError, match="connected"):
        validate_region_mesh(points, ((0, 1, 2), (3, 4, 5)), boundary)
