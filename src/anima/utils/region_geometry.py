"""Validation and triangulation of single-contour planar regions."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

from anima.latex.triangulation import get_triangulator
from anima.utils.polyline_morph import Point, polygon_winding

Face = tuple[int, int, int]
_ExactPoint = tuple[int, int]


def _exact_points(points: tuple[Point, ...]) -> tuple[_ExactPoint, ...]:
    if any(not math.isfinite(value) for point in points for value in point):
        raise ValueError("Region coordinates must be finite.")
    ratios = tuple(tuple(float(value).as_integer_ratio() for value in point) for point in points)
    # Binary-float denominators are powers of two, so the largest is a common denominator.
    denominator = max((ratio[1] for point in ratios for ratio in point), default=1)
    return tuple(
        (point[0][0] * (denominator // point[0][1]), point[1][0] * (denominator // point[1][1])) for point in ratios
    )


def _orientation(a: _ExactPoint, b: _ExactPoint, c: _ExactPoint) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: _ExactPoint, b: _ExactPoint, point: _ExactPoint) -> bool:
    return (
        _orientation(a, b, point) == 0
        and min(a[0], b[0]) <= point[0] <= max(a[0], b[0])
        and min(a[1], b[1]) <= point[1] <= max(a[1], b[1])
    )


def _intersects(a: _ExactPoint, b: _ExactPoint, c: _ExactPoint, d: _ExactPoint) -> bool:
    ab_c, ab_d = _orientation(a, b, c), _orientation(a, b, d)
    cd_a, cd_b = _orientation(c, d, a), _orientation(c, d, b)
    return (
        (ab_c * ab_d < 0 and cd_a * cd_b < 0)
        or _on_segment(a, b, c)
        or _on_segment(a, b, d)
        or _on_segment(c, d, a)
        or _on_segment(c, d, b)
    )


def _certify_edges(points: tuple[Point, ...], edges: set[tuple[int, int]]) -> None:
    exact = _exact_points(points)
    ordered = sorted(edges)
    for i, (a, b) in enumerate(ordered):
        if exact[a] == exact[b]:
            raise ValueError("A region contains a zero-length edge.")
        for c, d in ordered[i + 1 :]:
            if any(
                max(points[a][axis], points[b][axis]) < min(points[c][axis], points[d][axis])
                or max(points[c][axis], points[d][axis]) < min(points[a][axis], points[b][axis])
                for axis in (0, 1)
            ):
                continue
            shared = {a, b} & {c, d}
            if shared:
                common = next(iter(shared))
                other_a = b if a == common else a
                other_b = d if c == common else c
                p, q, r = exact[other_a], exact[common], exact[other_b]
                dot = (p[0] - q[0]) * (r[0] - q[0]) + (p[1] - q[1]) * (r[1] - q[1])
                if _orientation(p, q, r) == 0 and dot > 0:
                    raise ValueError("Adjacent region edges overlap.")
            elif _intersects(exact[a], exact[b], exact[c], exact[d]):
                raise ValueError("Region edges intersect.")


def _canonical_ring(points: tuple[Point, ...]) -> tuple[Point, ...]:
    ring = list(points)
    while True:
        exact = _exact_points(tuple(ring))
        keep = [
            point
            for i, point in enumerate(ring)
            if _orientation(exact[i - 1], exact[i], exact[(i + 1) % len(ring)]) != 0
        ]
        if len(keep) == len(ring):
            break
        ring = keep
    if len(ring) < 3:
        raise ValueError("A region boundary must enclose a non-zero area.")
    if polygon_winding(tuple(ring)) < 0:
        ring.reverse()
    start = min(range(len(ring)), key=ring.__getitem__)
    return tuple(ring[start:] + ring[:start])


def validate_region_mesh(points: tuple[Point, ...], faces: tuple[Face, ...], boundary: tuple[Point, ...]) -> None:
    """Prove that a triangular mesh fills one simple boundary exactly.

    All coordinates are treated as exact rationals. Mesh edges must form a
    planar, connected triangulation with exactly one boundary cycle. Collinear
    subdivisions of the boundary are permitted.

    Args:
        points: Mesh vertices.
        faces: Triangular faces indexing the vertices.
        boundary: Simple polygon vertices without a repeated terminal vertex.

    Raises:
        ValueError: If the mesh is invalid or does not fill the boundary.
    """
    polygon_winding(boundary)
    if len(set(boundary)) != len(boundary):
        raise ValueError("A region boundary must have distinct vertices.")
    count = len(boundary)
    _certify_edges(boundary, {(min(i, (i + 1) % count), max(i, (i + 1) % count)) for i in range(count)})
    if not faces or len(set(points)) != len(points):
        raise ValueError("A filled region needs faces and distinct mesh vertices.")
    exact = _exact_points(points)
    edges: Counter[tuple[int, int]] = Counter()
    directions: Counter[tuple[int, int]] = Counter()
    face_edges: list[set[tuple[int, int]]] = []
    for face in faces:
        if len(set(face)) != 3 or any(index < 0 or index >= len(points) for index in face):
            raise ValueError("A filled region contains an invalid triangle.")
        a, b, c = face
        orientation = _orientation(exact[a], exact[b], exact[c])
        if orientation == 0:
            raise ValueError("A filled region contains a degenerate triangle.")
        if orientation < 0:
            b, c = c, b
        current_edges: set[tuple[int, int]] = set()
        for start, end in ((a, b), (b, c), (c, a)):
            edge = (min(start, end), max(start, end))
            edges[edge] += 1
            directions[(start, end)] += 1
            current_edges.add(edge)
        face_edges.append(current_edges)
    if any(count > 2 for count in edges.values()) or any(
        count == 2 and (directions[(a, b)] != 1 or directions[(b, a)] != 1) for (a, b), count in edges.items()
    ):
        raise ValueError("A filled region contains overlapping or non-manifold faces.")
    _certify_edges(points, set(edges))

    boundary_edges = {edge for edge, count in edges.items() if count == 1}
    neighbours: dict[int, list[int]] = defaultdict(list)
    for a, b in boundary_edges:
        neighbours[a].append(b)
        neighbours[b].append(a)
    if not neighbours or any(len(adjacent) != 2 for adjacent in neighbours.values()):
        raise ValueError("A filled region must have one simple boundary.")
    start = min(neighbours)
    ring = [start]
    previous, current = start, neighbours[start][0]
    while current != start:
        if current in ring:
            raise ValueError("A filled region must have one simple boundary.")
        ring.append(current)
        first, second = neighbours[current]
        previous, current = current, first if second == previous else second
    if len(ring) != len(neighbours):
        raise ValueError("A filled region must have exactly one boundary and no holes.")

    visited = {0}
    pending = [0]
    while pending:
        index = pending.pop()
        for other in range(len(faces)):
            if other not in visited and face_edges[index] & face_edges[other]:
                visited.add(other)
                pending.append(other)
    if len(visited) != len(faces):
        raise ValueError("A filled region must be connected.")
    if _canonical_ring(tuple(points[index] for index in ring)) != _canonical_ring(boundary):
        raise ValueError("The fill boundary does not match the sampled outline.")


def _ear_clip(boundary: tuple[Point, ...]) -> tuple[Face, ...]:
    winding = polygon_winding(boundary)
    if len(set(boundary)) != len(boundary):
        raise ValueError("A region boundary must have distinct vertices.")
    count = len(boundary)
    _certify_edges(boundary, {(min(i, (i + 1) % count), max(i, (i + 1) % count)) for i in range(count)})
    exact = _exact_points(boundary)
    remaining = list(range(count))
    if winding < 0:
        remaining.reverse()
    faces: list[Face] = []
    while len(remaining) > 3:
        for i, current in enumerate(remaining):
            previous, following = remaining[i - 1], remaining[(i + 1) % len(remaining)]
            a, b, c = exact[previous], exact[current], exact[following]
            if _orientation(a, b, c) <= 0:
                continue
            if any(
                _orientation(a, b, exact[other]) >= 0
                and _orientation(b, c, exact[other]) >= 0
                and _orientation(c, a, exact[other]) >= 0
                for other in remaining
                if other not in (previous, current, following)
            ):
                continue
            faces.append((previous, current, following))
            remaining.pop(i)
            break
        else:
            raise ValueError("Could not triangulate the simple region.")
    faces.append((remaining[0], remaining[1], remaining[2]))
    return tuple(faces)


def triangulate_region(boundary: tuple[Point, ...]) -> tuple[Face, ...]:
    """Triangulate and validate a simple polygon without holes.

    Args:
        boundary: Polygon vertices without a repeated terminal vertex.

    Returns:
        Validated triangular faces indexing the boundary.

    Raises:
        ValueError: If triangulation cannot be validated.
    """
    triangles = get_triangulator().triangulate(np.asarray(boundary, dtype=np.float64))
    faces = tuple((int(face[0]), int(face[1]), int(face[2])) for face in triangles)
    try:
        validate_region_mesh(boundary, faces, boundary)
    except ValueError:
        faces = _ear_clip(boundary)
        validate_region_mesh(boundary, faces, boundary)
    return faces
