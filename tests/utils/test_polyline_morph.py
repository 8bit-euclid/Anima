"""Tests for continuous-time polyline morph certification."""

import pytest

from anima.utils.polyline_morph import certify_polyline_morph, correspond_polylines, polygon_winding


def test_correspondence_preserves_original_vertices_and_endpoints():
    source = ((0.0, 0.0), (1.0, 1.0), (2.0, 0.0))
    target = ((0.0, 0.0), (3.0, 0.0))
    a, b = correspond_polylines(source, target)
    assert a == source
    assert b == ((0.0, 0.0), (1.5, 0.0), (3.0, 0.0))
    certify_polyline_morph(a, b)


def test_rejects_between_frame_edge_collapse():
    with pytest.raises(ValueError, match="zero-length"):
        certify_polyline_morph(((0.0, 0.0), (1.0, 0.0)), ((1.0, 0.0), (0.0, 0.0)))


def test_rejects_self_intersecting_input():
    curve = ((0.0, 0.0), (2.0, 2.0), (0.0, 2.0), (2.0, 0.0))
    with pytest.raises(ValueError, match="intersect"):
        certify_polyline_morph(curve, curve)


def test_rejects_between_frame_intersection_even_when_endpoints_are_simple():
    source = ((2.0, 1.0), (-4.0, 0.0), (4.0, 2.0), (-2.0, -2.0))
    destination = ((-4.0, -3.0), (1.0, -2.0), (-1.0, 0.0), (0.0, 2.0))
    certify_polyline_morph(source, source)
    certify_polyline_morph(destination, destination)
    middle = tuple(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(source, destination))
    certify_polyline_morph(middle, middle)
    with pytest.raises(ValueError, match="intersect"):
        certify_polyline_morph(source, destination)


def test_rejects_non_dyadic_collapse_even_if_not_sampled():
    source = ((0.0, 0.0), (1.0, 0.0))
    destination = ((0.0, 0.0), (-2.0, 0.0))
    with pytest.raises(ValueError, match="certify"):
        certify_polyline_morph(source, destination)


def test_rejects_adjacent_edge_overlap():
    curve = ((0.0, 0.0), (2.0, 0.0), (1.0, 0.0))
    with pytest.raises(ValueError, match="overlap"):
        certify_polyline_morph(curve, curve)


def test_allows_straight_subdivided_edges():
    source = ((0.0, 0.0), (1.0, 0.0), (2.0, 0.0))
    target = ((0.0, 1.0), (1.0, 1.0), (2.0, 1.0))
    certify_polyline_morph(source, target)


def test_closed_correspondence_preserves_vertices_without_duplicating_seam():
    source = ((0.0, 0.0), (2.0, 0.0), (1.0, 2.0))
    target = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    a, b = correspond_polylines(source, target, closed=True)
    assert set(source) <= set(a)
    assert set(target) <= set(b)
    assert a[0] != a[-1]
    assert b[0] != b[-1]
    assert len(a) == len(b)
    certify_polyline_morph(a, b, closed=True)


def test_rejects_zero_area_and_duplicate_closed_vertices():
    with pytest.raises(ValueError, match="area"):
        certify_polyline_morph(((0.0, 0.0), (1.0, 0.0), (2.0, 0.0)), ((0.0, 0.0), (1.0, 0.0), (2.0, 0.0)), closed=True)
    square = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    with pytest.raises(ValueError, match="zero-length"):
        certify_polyline_morph(square + (square[0],), square + (square[0],), closed=True)


def test_closed_checks_closing_edge_intersections():
    points = ((-1.0, -3.0), (2.0, 3.0), (-3.0, 2.0), (-2.0, 4.0), (1.0, 4.0))
    certify_polyline_morph(points, points)
    with pytest.raises(ValueError, match="intersect"):
        certify_polyline_morph(points, points, closed=True)


def test_closed_checks_closing_edge_between_frames():
    source = ((-5.0, -1.0), (5.0, -5.0), (-3.0, -1.0), (4.0, -1.0), (4.0, 3.0))
    destination = ((3.0, -5.0), (3.0, -2.0), (1.0, -3.0), (-3.0, 5.0), (-5.0, -1.0))
    certify_polyline_morph(source, source, closed=True)
    certify_polyline_morph(destination, destination, closed=True)
    certify_polyline_morph(source, destination)
    with pytest.raises(ValueError, match="intersect"):
        certify_polyline_morph(source, destination, closed=True)


def test_closed_rejects_collapse_at_intermediate_time():
    source = ((0.0, 0.0), (2.0, 0.0), (1.0, 2.0))
    destination = tuple((-x, -y) for x, y in source)
    assert polygon_winding(source) == polygon_winding(destination)
    with pytest.raises(ValueError, match="zero-length"):
        certify_polyline_morph(source, destination, closed=True)
