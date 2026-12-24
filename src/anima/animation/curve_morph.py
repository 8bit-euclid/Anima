"""Certified morphs between planar Bézier curves."""

from __future__ import annotations

import math
from datetime import timedelta
from fractions import Fraction

import bpy

from anima.animation.effects import Effect
from anima.globals.general import Vector
from anima.materials.solid_style import solid_material_style
from anima.materials.texture import TEXTURE_GROUP_NODE
from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.curve_profile import profile_image
from anima.primitives.curves import Curve
from anima.utils.geometry import flatten_cubic_bezier
from anima.utils.polyline_morph import (
    Point,
    certify_polyline_morph,
    correspond_closed_polylines,
    correspond_polylines,
    polygon_winding,
)
from anima.utils.polyline_routes import Route, route_polyline_morph
from anima.utils.smooth_curve_fit import Cubic


def _leaves(curve: Curve, *, allow_loop: bool = False) -> list[BezierSpline]:
    if isinstance(curve, CurveLoop) and not allow_loop:
        raise ValueError("A closed loop cannot be nested inside a curve chain.")
    if curve.param_0 != 0.0 or curve.param_1 != 1.0:
        raise ValueError("Partially revealed curves are not supported.")
    if curve.attachment_0 is not None or curve.attachment_1 is not None:
        raise ValueError("Curve attachments are not supported.")
    if curve._texture_set is not None:
        raise ValueError("Textured curves are not supported.")
    if isinstance(curve, CurveChain):
        if curve._joints or set(curve.children) != set(curve.curves) or curve.object.modifiers:
            raise ValueError("Curve chains with joints, extra children or modifiers are not supported.")
        return [leaf for child in curve.curves for leaf in _leaves(child)]
    if not isinstance(curve, BezierSpline):
        raise TypeError(f"Unsupported curve type: {type(curve).__name__}.")
    if curve.children or curve.object.modifiers or curve.object.data.shape_keys:
        raise ValueError("Curves with children, modifiers or shape keys are not supported.")
    if len(curve.object.data.splines) != 1 or curve.object.data.splines[0].use_cyclic_u:
        raise ValueError("Only one open Bézier spline is supported.")
    if profile_image(curve) is not None:
        raise ValueError("Curve width profiles are not supported.")
    for material in curve.object.data.materials:
        if material is not None and material.animation_data:
            raise ValueError("Animated curve materials are not supported.")
        if material is not None and material.node_tree is not None:
            if material.node_tree.nodes.get(TEXTURE_GROUP_NODE) or any(
                node.type == "TEX_IMAGE" for node in material.node_tree.nodes
            ):
                raise ValueError("Textured curve materials are not supported.")
            if material.node_tree.animation_data or any(
                node.type not in {"BSDF_PRINCIPLED", "OUTPUT_MATERIAL"} for node in material.node_tree.nodes
            ):
                raise ValueError("Animated or custom curve materials are not supported.")
    return [curve]


def _control_segments(curve: Curve, *, closed: bool) -> tuple[tuple[Cubic, ...], list[BezierSpline]]:
    leaves = _leaves(curve, allow_loop=closed)
    if not leaves:
        raise ValueError("A curve chain must contain at least one curve.")
    segments: list[Cubic] = []
    for leaf in leaves:
        matrix = leaf.object.matrix_world
        if any(not math.isfinite(float(value)) for row in matrix for value in row) or any(
            matrix[2][index] != 0.0 for index in (0, 1, 3)
        ):
            raise ValueError("Curve transforms must preserve the world XY plane.")
        spline = leaf.object.data.splines[0]
        anchors = spline.bezier_points
        for index in range(len(anchors) - 1):
            controls = [matrix @ point for point in leaf._control_points(index)]
            if any(not all(math.isfinite(value) for value in point) or point.z != 0.0 for point in controls):
                raise ValueError("Curves must have finite control points in the world XY plane.")
            p0, h0, h1, p1 = [(float(point.x), float(point.y)) for point in controls]
            if segments and segments[-1][-1] != p0:
                raise ValueError("Curve chain segments must be connected in world coordinates.")
            segments.append((p0, h0, h1, p1))
    return tuple(segments), leaves


def _sample(curve: Curve, angle: float, *, closed: bool) -> tuple[tuple[Point, ...], list[BezierSpline]]:
    segments, leaves = _control_segments(curve, closed=closed)
    points: list[Point] = []
    for p0, h0, h1, p1 in segments:
        segment = flatten_cubic_bezier(p0, h0, h1, p1, angle)
        if points:
            points.pop()
        points.extend(segment)
        points.append(p1)
    if closed:
        if len(points) < 4 or points[0] != points[-1]:
            raise ValueError("A closed curve must have at least three edges and be connected in world coordinates.")
        return tuple(points[:-1]), leaves
    if len(points) < 2 or points[0] == points[-1]:
        raise ValueError("An open curve must have distinct endpoints.")
    return tuple(points), leaves


def _split_seam(route: Route) -> Route:
    # Put the rendered seam inside an edge so its two ends meet with the same tangent.
    def quantise(points: tuple[Point, ...]) -> tuple[Point, ...]:
        vectors = [Vector((x, y, 0.0)) for x, y in points]
        return tuple((float(vector.x), float(vector.y)) for vector in vectors)

    route = tuple(quantise(points) for points in route)
    count = len(route[0])

    def length_squared(points: tuple[Point, ...], index: int) -> float:
        a, b = points[index], points[(index + 1) % count]
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2

    index = max(range(count), key=lambda i: min(length_squared(points, i) for points in route))

    def split(points: tuple[Point, ...]) -> tuple[Point, ...]:
        a, b = points[index], points[(index + 1) % count]
        middle = Vector(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.0))
        ordered = points[index + 1 :] + points[: index + 1]
        return ((float(middle.x), float(middle.y)), *ordered)

    result = tuple(split(points) for points in route)
    for source, destination in zip(result, result[1:]):
        certify_polyline_morph(source, destination, closed=True)
    return result


def _correspond_loops(source: tuple[Point, ...], destination: tuple[Point, ...]) -> Route:
    if polygon_winding(source) != polygon_winding(destination):
        destination = (destination[0], *reversed(destination[1:]))

    count = len(destination)
    source_mean = tuple(math.fsum(point[axis] / len(source) for point in source) for axis in (0, 1))
    destination_mean = tuple(math.fsum(point[axis] / count for point in destination) for axis in (0, 1))
    anchor = tuple(source[0][axis] - source_mean[axis] + destination_mean[axis] for axis in (0, 1))
    vertex_phases = {Fraction(index, count) for index in range(count)}
    phases = vertex_phases.copy()
    alignments = math.lcm(len(source), count)
    for index, start in enumerate(destination):
        end = destination[(index + 1) % count]
        dx, dy = end[0] - start[0], end[1] - start[1]
        length_squared = dx * dx + dy * dy
        fraction = ((anchor[0] - start[0]) * dx + (anchor[1] - start[1]) * dy) / length_squared
        if 0.0 < fraction < 1.0:
            phase = (Fraction(index) + Fraction.from_float(fraction)) / count
            phases.add(phase)
            # Near-coincident subdivisions can collapse when Blender stores coordinates as floats.
            aligned = Fraction(round(phase * alignments), alignments)
            if abs(float(phase - aligned)) <= math.ldexp(1.0, -23):
                phases.add(aligned % 1)

    last_error: ValueError | None = None
    ranked = sorted((correspond_closed_polylines(source, destination, phase)[2], phase) for phase in phases)
    for _, phase in ranked:
        a, b, _ = correspond_closed_polylines(source, destination, phase)
        try:
            route = _split_seam((a, b))
        except ValueError as error:
            last_error = error
        else:
            return route
    fallback = sorted(
        (
            sum((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for p, q in zip(a, b)),
            phase,
        )
        for phase in vertex_phases
        for a, b, _ in (correspond_closed_polylines(source, destination, phase),)
    )
    for _, phase in fallback:
        a, b, _ = correspond_closed_polylines(source, destination, phase)
        try:
            route = _split_seam(route_polyline_morph(a, b, closed=True))
        except ValueError as error:
            last_error = error
        else:
            return route
    raise ValueError("Could not certify a closed-curve route for any destination seam.") from last_error


def _source_style(leaves: list[BezierSpline]) -> tuple[float, float, bpy.types.Material | None]:
    style: tuple[float, float, bpy.types.Material | None] | None = None
    for leaf in leaves:
        matrix = leaf.object.matrix_world
        x = (float(matrix[0][0]), float(matrix[1][0]))
        y = (float(matrix[0][1]), float(matrix[1][1]))
        sx, sy = math.hypot(*x), math.hypot(*y)
        if (
            sx == 0.0
            or not math.isclose(sx, sy, rel_tol=1e-6)
            or not math.isclose(x[0] * y[0] + x[1] * y[1], 0.0, abs_tol=1e-6 * sx * sy)
        ):
            raise ValueError("Source styling requires a uniform planar scale.")
        if not math.isfinite(leaf.width) or not math.isfinite(leaf.bias):
            raise ValueError("Source width and bias must be finite.")
        materials = leaf.object.data.materials
        if len(materials) > 1:
            raise ValueError("Curves with multiple materials are not supported.")
        material = materials[0] if materials else None
        bias = leaf.bias if x[0] * y[1] - x[1] * y[0] > 0 else -leaf.bias
        current = (leaf.width * sx, bias, material)
        if style is not None and (
            current[:2] != style[:2]
            or (material != style[2] and solid_material_style(material) != solid_material_style(style[2]))
        ):
            raise ValueError("Curve chain segments must share the same width, bias and material.")
        style = current
    if style is None:
        raise ValueError("A source curve needs at least one segment.")
    return style


def _curve_route(source: tuple[Point, ...], destination: tuple[Point, ...], *, closed: bool) -> Route:
    certify_polyline_morph(source, source, closed=closed)
    certify_polyline_morph(destination, destination, closed=closed)
    if closed:
        return _correspond_loops(source, destination)
    source, destination = correspond_polylines(source, destination)
    return route_polyline_morph(source, destination)


class CurveMorph(Effect):
    """Morph two open curves or two closed loops using a certified polyline.

    Input geometry is snapshotted in world XY coordinates. The independent
    result is available as ``target``. Only the sampled mathematical centreline
    is certified; sampling and Blender's floating-point rendering are approximate.
    """

    target: Curve

    def __init__(
        self,
        source: Curve,
        destination: Curve,
        *,
        max_turning_angle: float = math.radians(2.0),
        name: str = "CurveMorph",
    ) -> None:
        """Create and certify the morph before creating its result curve.

        Args:
            source: Open Bézier curve, compatible chain, or closed curve loop.
            destination: A compatible curve or loop with the same closure as the source.
            max_turning_angle: Maximum input segment turning angle, in radians.
            name: Name of the independent result curve.

        Raises:
            TypeError: If an input curve type is unsupported.
            ValueError: If inputs, styling, or the motion are invalid or cannot be certified.
        """
        if not math.isfinite(max_turning_angle) or not 0.0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        closed = isinstance(source, CurveLoop)
        if closed != isinstance(destination, CurveLoop):
            raise ValueError("Both curves must have the same closure.")
        bpy.context.view_layer.update()
        source_points, source_leaves = _sample(source, max_turning_angle, closed=closed)
        destination_points, _ = _sample(destination, max_turning_angle, closed=closed)
        style = _source_style(source_leaves)
        route = _curve_route(source_points, destination_points, closed=closed)
        self._initialise(route, style, closed=closed, name=name)

    @classmethod
    def _from_route(
        cls,
        route: Route,
        style: tuple[float, float, bpy.types.Material | None],
        *,
        closed: bool,
        name: str,
    ) -> CurveMorph:
        effect = cls.__new__(cls)
        effect._initialise(route, style, closed=closed, name=name)
        return effect

    def _initialise(
        self,
        route: Route,
        style: tuple[float, float, bpy.types.Material | None],
        *,
        closed: bool,
        name: str,
    ) -> None:
        self._closed = closed
        width, bias, material = style
        self._route = route

        vertices = self._route[0] + ((self._route[0][0],) if self._closed else ())
        self._spline = BezierSpline([(x, y, 0.0) for x, y in vertices], width=width, bias=bias, name=name)
        for index in range(len(vertices)):
            self._spline._set_handle_type("LEFT", index, "VECTOR", update_length=False)
            self._spline._set_handle_type("RIGHT", index, "VECTOR", update_length=False)
        self._spline._update_length()
        if material is not None:
            self._spline.object.data.materials.append(material.copy())
        target: Curve = (
            CurveLoop([self._spline], width=width, bias=bias, create_joints=False, name=name)
            if self._closed
            else self._spline
        )
        super().__init__(target)

    def _points_at_progress(self, progress: float) -> tuple[Vector, ...]:
        count = len(self._route) - 1
        position = progress * count
        step = min(int(position), count - 1)
        fraction = position - step
        if count > 1:
            fraction = fraction * fraction * (3 - 2 * fraction)
        return tuple(
            Vector(
                (
                    source[0] + fraction * (destination[0] - source[0]),
                    source[1] + fraction * (destination[1] - source[1]),
                    0.0,
                )
            )
            for source, destination in zip(self._route[step], self._route[step + 1])
        )

    def _apply(self, progress: float, elapsed: timedelta | None) -> None:
        for index, point in enumerate(self._points_at_progress(progress)):
            self._spline.spline_point(index).co = point
        if self._closed:
            self._spline.spline_point(len(self._route[0])).co = self._spline.spline_point(0).co
        self._spline._update_length()
        if isinstance(self.target, CurveLoop):
            self.target._update_length()
            self.target._refresh_param_state()
        else:
            self.target._update_param_0()
            self.target._update_param_1()
