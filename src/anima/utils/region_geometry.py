"""Validation and triangulation of planar regions."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

from anima.latex.triangulation import get_triangulator
from anima.utils.exact_predicates import orientation as _orientation, segments_intersect as _intersects
from anima.utils.polyline_morph import Point, polygon_winding

Face = tuple[int, int, int]
_ExactPoint = tuple[int, int]
_EdgeBox = tuple[float, float, float, float, int, int]


def _exact_points(points: tuple[Point, ...]) -> tuple[_ExactPoint, ...]:
    if any(not math.isfinite(value) for point in points for value in point):
        raise ValueError("Region coordinates must be finite.")
    ratios = tuple(tuple(float(value).as_integer_ratio() for value in point) for point in points)
    # Binary-float denominators are powers of two, so the largest is a common denominator.
    denominator = max((ratio[1] for point in ratios for ratio in point), default=1)
    return tuple(
        (point[0][0] * (denominator // point[0][1]), point[1][0] * (denominator // point[1][1])) for point in ratios
    )


def _certify_edges(points: tuple[Point, ...], edges: set[tuple[int, int]]) -> None:
    exact = _exact_points(points)
    boxes: list[_EdgeBox] = []
    for a, b in edges:
        if exact[a] == exact[b]:
            raise ValueError("A region contains a zero-length edge.")
        boxes.append(
            (
                min(points[a][0], points[b][0]),
                max(points[a][0], points[b][0]),
                min(points[a][1], points[b][1]),
                max(points[a][1], points[b][1]),
                a,
                b,
            )
        )
    # Keep touching boxes: their edges still need exact intersection checks.
    active: list[_EdgeBox] = []
    for box in sorted(boxes):
        x_min, _, y_min, y_max, a, b = box
        active = [other for other in active if other[1] >= x_min]
        for _, _, other_y_min, other_y_max, c, d in active:
            if y_max < other_y_min or other_y_max < y_min:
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
        active.append(box)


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


def _contains(ring: tuple[_ExactPoint, ...], point: _ExactPoint) -> bool:
    winding = 0
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if a[1] <= point[1] < b[1] and _orientation(a, b, point) > 0:
            winding += 1
        elif b[1] <= point[1] < a[1] and _orientation(a, b, point) < 0:
            winding -= 1
    return winding != 0


def validate_contours(boundary: tuple[Point, ...], holes: tuple[tuple[Point, ...], ...] = ()) -> None:
    """Validate a simple outer boundary and strictly contained disjoint holes."""
    rings = (boundary, *holes)
    points = tuple(point for ring in rings for point in ring)
    if len(set(points)) != len(points):
        raise ValueError("Region contours must have distinct vertices.")
    edges: set[tuple[int, int]] = set()
    offset = 0
    for ring in rings:
        polygon_winding(ring)
        count = len(ring)
        edges.update(
            (min(offset + i, offset + (i + 1) % count), max(offset + i, offset + (i + 1) % count)) for i in range(count)
        )
        offset += count
    _certify_edges(points, edges)
    exact = _exact_points(points)
    exact_rings: list[tuple[_ExactPoint, ...]] = []
    offset = 0
    for ring in rings:
        exact_rings.append(exact[offset : offset + len(ring)])
        offset += len(ring)
    for i, hole in enumerate(exact_rings[1:], start=1):
        if not _contains(exact_rings[0], hole[0]):
            raise ValueError("A hole must lie strictly inside the outer boundary.")
        if any(_contains(other, hole[0]) for j, other in enumerate(exact_rings[1:], start=1) if i != j):
            raise ValueError("Holes must not be nested.")


def validate_region_mesh(
    points: tuple[Point, ...],
    faces: tuple[Face, ...],
    boundary: tuple[Point, ...],
    holes: tuple[tuple[Point, ...], ...] = (),
) -> None:
    """Prove that a triangular mesh fills the specified domain exactly.

    All coordinates are treated as exact rationals. Mesh edges must form a
    planar, connected triangulation with the specified boundary cycles.
    Collinear subdivisions of the boundaries are permitted.

    Args:
        points: Mesh vertices.
        faces: Triangular faces indexing the vertices.
        boundary: Simple polygon vertices without a repeated terminal vertex.
        holes: Simple hole boundaries without repeated terminal vertices.

    Raises:
        ValueError: If the mesh is invalid or does not fill the boundary.
    """
    validate_contours(boundary, holes)
    if not faces or len(set(points)) != len(points):
        raise ValueError("A filled region needs faces and distinct mesh vertices.")
    exact = _exact_points(points)
    edges: Counter[tuple[int, int]] = Counter()
    directions: Counter[tuple[int, int]] = Counter()
    face_edges: list[set[tuple[int, int]]] = []
    edge_faces: dict[tuple[int, int], list[int]] = defaultdict(list)
    for face_index, face in enumerate(faces):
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
            edge_faces[edge].append(face_index)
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
        raise ValueError("A filled region must have simple boundaries.")
    unseen = set(neighbours)
    rings: list[tuple[Point, ...]] = []
    while unseen:
        start = min(unseen)
        ring = [start]
        ring_vertices = {start}
        previous, current = start, neighbours[start][0]
        while current != start:
            if current not in unseen or current in ring_vertices:
                raise ValueError("A filled region must have simple boundaries.")
            ring.append(current)
            ring_vertices.add(current)
            first, second = neighbours[current]
            previous, current = current, first if second == previous else second
        unseen.difference_update(ring_vertices)
        rings.append(tuple(points[index] for index in ring))

    visited = {0}
    pending = [0]
    while pending:
        index = pending.pop()
        for edge in face_edges[index]:
            for other in edge_faces[edge]:
                if other not in visited:
                    visited.add(other)
                    pending.append(other)
    if len(visited) != len(faces):
        raise ValueError("A filled region must be connected.")
    if {_canonical_ring(ring) for ring in rings} != {_canonical_ring(ring) for ring in (boundary, *holes)}:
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


def triangulate_region(boundary: tuple[Point, ...], holes: tuple[tuple[Point, ...], ...] = ()) -> tuple[Face, ...]:
    """Triangulate and validate a simple polygon with optional holes.

    Args:
        boundary: Polygon vertices without a repeated terminal vertex.
        holes: Hole boundaries without repeated terminal vertices.

    Returns:
        Validated triangular faces indexing the concatenated boundary and holes.

    Raises:
        ValueError: If triangulation cannot be validated.
    """
    outer = np.asarray(boundary, dtype=np.float64)
    inner = [np.asarray(hole, dtype=np.float64) for hole in holes]
    triangles = get_triangulator().triangulate(outer, inner)
    points = boundary + tuple(point for hole in holes for point in hole)
    faces = tuple((int(face[0]), int(face[1]), int(face[2])) for face in triangles)
    try:
        validate_region_mesh(points, faces, boundary, holes)
    except ValueError:
        if holes:
            triangles = get_triangulator("blender").triangulate(outer, inner)
            faces = tuple((int(face[0]), int(face[1]), int(face[2])) for face in triangles)
            try:
                validate_region_mesh(points, faces, boundary, holes)
            except ValueError as error:
                raise ValueError("Neither triangulator produced a valid holed-region mesh.") from error
        else:
            faces = _ear_clip(boundary)
            validate_region_mesh(boundary, faces, boundary)
    return faces
