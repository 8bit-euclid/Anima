"""Tests for single-contour mesh validation and triangulation."""

import pytest

from anima.utils.region_geometry import triangulate_region, validate_region_mesh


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
