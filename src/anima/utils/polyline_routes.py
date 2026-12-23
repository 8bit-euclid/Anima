"""Certified contraction-and-lifting routes for planar paths and cycles.

This is a restricted construction based on the recursive approach in
https://arxiv.org/abs/1402.4364, without its general preprocessing step.
"""

from __future__ import annotations

import math

from anima.utils.polyline_morph import Point, certify_polyline_morph

Polyline = tuple[Point, ...]
Route = tuple[Polyline, ...]


def _certified(source: Polyline, destination: Polyline, *, closed: bool) -> bool:
    try:
        certify_polyline_morph(source, destination, closed=closed)
    except ValueError:
        return False
    return True


def _base_route(source: Polyline, destination: Polyline, *, closed: bool) -> Route | None:
    if not closed and source[0] == destination[0]:
        pivot = source[0]
    elif not closed and source[-1] == destination[-1]:
        pivot = source[-1]
    else:
        pivot = (
            sum(point[0] for point in source) / len(source),
            sum(point[1] for point in source) / len(source),
        )
    # A half-turn cannot itself be a linear step without collapsing the drawing.
    for sign in (1, -1):
        x, y = pivot
        quarter = tuple((x - sign * (py - y), y + sign * (px - x)) for px, py in source)
        if not _certified(source, quarter, closed=closed):
            continue
        if _certified(quarter, destination, closed=closed):
            return (source, quarter, destination)
        half = tuple((2 * x - px, 2 * y - py) for px, py in source)
        if _certified(quarter, half, closed=closed) and _certified(half, destination, closed=closed):
            return (source, quarter, half, destination)
    return None


def _lift_candidates(
    drawing: Polyline, vertex: int, parent: int, radius: float, directions: tuple[float, ...]
) -> tuple[Polyline, ...]:
    centre = drawing[parent]
    candidates: list[Polyline] = []
    for angle in directions:
        point = (centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle))
        if point != centre and all(math.isfinite(value) for value in point):
            candidates.append((*drawing[:vertex], point, *drawing[vertex:]))
    return tuple(candidates)


def _directions(drawing: Polyline, parent: int, source_vector: Point, destination_vector: Point) -> tuple[float, ...]:
    centre = drawing[parent]
    rays = [
        math.atan2(point[1] - centre[1], point[0] - centre[0])
        for index, point in enumerate(drawing)
        if index != parent and point != centre
    ]
    rays.extend(
        (math.atan2(source_vector[1], source_vector[0]), math.atan2(destination_vector[1], destination_vector[0]))
    )
    rays.extend(index * math.pi / 2 for index in range(4))
    angles = sorted({angle % math.tau for angle in rays})
    middle = [((a + (b if b > a else b + math.tau)) / 2) % math.tau for a, b in zip(angles, angles[1:] + angles[:1])]
    return tuple(angles + middle)


def _lift_route(
    source: Polyline, destination: Polyline, reduced: Route, vertex: int, parent: int, *, closed: bool
) -> Route | None:
    source_vector = (source[vertex][0] - source[parent][0], source[vertex][1] - source[parent][1])
    destination_vector = (
        destination[vertex][0] - destination[parent][0],
        destination[vertex][1] - destination[parent][1],
    )
    reduced_parent = parent - (vertex < parent)
    points = [point for drawing in (source, destination, *reduced) for point in drawing]
    scale = max(max(point[axis] for point in points) - min(point[axis] for point in points) for axis in (0, 1))
    if not math.isfinite(scale) or scale <= 0:
        return None

    for exponent in (6, 10, 14, 18, 22):
        radius = math.ldexp(scale, -exponent)
        layers = [
            _lift_candidates(
                drawing,
                vertex,
                reduced_parent,
                radius,
                _directions(drawing, reduced_parent, source_vector, destination_vector),
            )
            for drawing in reduced
        ]
        paths: dict[Polyline, Route] = {source: (source,)}
        for layer in (*layers, (destination,)):
            following: dict[Polyline, Route] = {}
            for candidate in layer:
                for previous, route in paths.items():
                    if _certified(previous, candidate, closed=closed):
                        following[candidate] = (*route, candidate)
                        break
            paths = following
            if not paths:
                break
        if destination in paths:
            return paths[destination]
    return None


def _route(source: Polyline, destination: Polyline, *, closed: bool) -> Route | None:
    if _certified(source, destination, closed=closed):
        return (source, destination)
    if len(source) == (3 if closed else 2):
        return _base_route(source, destination, closed=closed)

    vertices = range(len(source)) if closed else range(1, len(source) - 1)
    for vertex in vertices:
        for parent in ((vertex - 1) % len(source), (vertex + 1) % len(source)):
            reduced_source = source[:vertex] + source[vertex + 1 :]
            reduced_destination = destination[:vertex] + destination[vertex + 1 :]
            if not _certified(reduced_source, reduced_source, closed=closed) or not _certified(
                reduced_destination, reduced_destination, closed=closed
            ):
                continue
            reduced = _route(reduced_source, reduced_destination, closed=closed)
            if reduced is not None:
                lifted = _lift_route(source, destination, reduced, vertex, parent, closed=closed)
                if lifted is not None:
                    return lifted
    return None


def route_polyline_morph(source: Polyline, destination: Polyline, *, closed: bool = False) -> Route:
    """Construct and certify a piecewise-linear morph of a path or cycle.

    The restricted contraction-and-lifting construction only tries vertices
    whose removal is valid in both input drawings. Every realised step is
    independently certified; candidate directions and clearances are finite.
    Endpoints of an open path are never contracted.

    Args:
        source: Source polyline vertices.
        destination: Corresponding destination vertices.
        closed: Whether the last vertex connects back to the first.

    Returns:
        A sequence of drawings joined by certified linear motions.

    Raises:
        ValueError: If an input is invalid or no route can be certified.
    """
    certify_polyline_morph(source, source, closed=closed)
    certify_polyline_morph(destination, destination, closed=closed)
    if len(source) != len(destination):
        raise ValueError("Corresponding polylines must have the same number of points.")
    try:
        route = _route(source, destination, closed=closed)
    except RecursionError as error:
        raise ValueError("The planar route exceeds the supported recursion depth.") from error
    if route is None:
        raise ValueError("Could not construct a certified planar route.")
    return route
