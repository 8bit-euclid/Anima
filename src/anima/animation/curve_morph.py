"""Certified direct morphs between open planar Bézier curves."""

from __future__ import annotations

import math
from datetime import timedelta

import bpy

from anima.animation.effects import Effect
from anima.globals.general import Vector
from anima.materials.texture import TEXTURE_GROUP_NODE
from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.curve_profile import profile_image
from anima.primitives.curves import Curve
from anima.utils.geometry import flatten_cubic_bezier
from anima.utils.polyline_morph import Point, certify_polyline_morph, correspond_polylines


def _leaves(curve: Curve) -> list[BezierSpline]:
    if isinstance(curve, CurveLoop):
        raise ValueError("Closed curves are not supported by direct open-curve morphs.")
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


def _sample(curve: Curve, angle: float) -> tuple[tuple[Point, ...], list[BezierSpline]]:
    leaves = _leaves(curve)
    if not leaves:
        raise ValueError("A curve chain must contain at least one curve.")
    points: list[Point] = []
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
            if points and points[-1] != p0:
                raise ValueError("Curve chain segments must be connected in world coordinates.")
            segment = flatten_cubic_bezier(p0, h0, h1, p1, angle)
            if points:
                points.pop()
            points.extend(segment)
            points.append(p1)
    if len(points) < 2 or points[0] == points[-1]:
        raise ValueError("An open curve must have distinct endpoints.")
    return tuple(points), leaves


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
        if style is not None and current != style:
            raise ValueError("Curve chain segments must share the same width, bias and material.")
        style = current
    if style is None:
        raise ValueError("A source curve needs at least one segment.")
    return style


class CurveMorph(Effect):
    """Morph two open curves using a continuously certified polyline.

    Input geometry is snapshotted in world XY coordinates. The independent
    result is available as ``target``. Only the sampled mathematical centreline
    is certified; sampling and Blender's floating-point rendering are approximate.
    """

    target: BezierSpline

    def __init__(
        self,
        source: Curve,
        destination: Curve,
        *,
        max_turning_angle: float = math.radians(2.0),
        name: str = "CurveMorph",
    ) -> None:
        """Create and certify the direct morph before creating its result curve.

        Args:
            source: Open Bézier curve or compatible chain.
            destination: Open Bézier curve or compatible chain.
            max_turning_angle: Maximum input segment turning angle, in radians.
            name: Name of the independent result curve.

        Raises:
            TypeError: If an input curve type is unsupported.
            ValueError: If inputs, styling, or the direct motion are invalid or cannot be certified.
        """
        if not math.isfinite(max_turning_angle) or not 0.0 < max_turning_angle < math.pi:
            raise ValueError("max_turning_angle must be finite and between 0 and pi.")
        bpy.context.view_layer.update()
        source_points, source_leaves = _sample(source, max_turning_angle)
        destination_points, _ = _sample(destination, max_turning_angle)
        width, bias, material = _source_style(source_leaves)
        certify_polyline_morph(source_points, source_points)
        certify_polyline_morph(destination_points, destination_points)
        self._source, self._destination = correspond_polylines(source_points, destination_points)
        certify_polyline_morph(self._source, self._destination)

        target = BezierSpline([(x, y, 0.0) for x, y in self._source], width=width, bias=bias, name=name)
        for index in range(len(self._source)):
            target._set_handle_type("LEFT", index, "VECTOR", update_length=False)
            target._set_handle_type("RIGHT", index, "VECTOR", update_length=False)
        target._update_length()
        if material is not None:
            target.object.data.materials.append(material.copy())
        super().__init__(target)

    def _apply(self, progress: float, elapsed: timedelta | None) -> None:
        for index, (source, destination) in enumerate(zip(self._source, self._destination)):
            self.target.spline_point(index).co = Vector(
                (
                    source[0] + progress * (destination[0] - source[0]),
                    source[1] + progress * (destination[1] - source[1]),
                    0.0,
                )
            )
        self.target._update_length()
        self.target._update_param_0()
        self.target._update_param_1()
