"""Constrain planar curve loops to the filled region of a mesh."""

from collections.abc import Iterator
from typing import cast

import bpy
from mathutils import Matrix, Vector  # pyright: ignore[reportMissingModuleSource]

from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveLoop
from anima.primitives.curves import Curve
from anima.primitives.endcaps import Endcap
from anima.primitives.mesh import Mesh

_GROUP_TAG = "anima_curve_containment"
_MODIFIER_NAME = "Anima Curve Containment"
_SAFE_BIAS = "anima_containment_safe_bias"


def _socket_identifier(group: bpy.types.GeometryNodeTree, name: str) -> str:
    return next(
        item.identifier
        for item in group.interface.items_tree
        if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == name
    )


def _containment_group() -> bpy.types.GeometryNodeTree:
    for group in bpy.data.node_groups:
        if group.bl_idname == "GeometryNodeTree" and group.get(_GROUP_TAG) == 1:
            return group

    group = bpy.data.node_groups.new(_MODIFIER_NAME, "GeometryNodeTree")
    group[_GROUP_TAG] = 1
    group.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket(name="Body", in_out="INPUT", socket_type="NodeSocketObject")
    group.interface.new_socket(name="Profile", in_out="INPUT", socket_type="NodeSocketObject")
    group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, links = group.nodes, group.links
    inputs = nodes.new("NodeGroupInput")
    output = nodes.new("NodeGroupOutput")

    profile = nodes.new("GeometryNodeObjectInfo")
    links.new(inputs.outputs["Profile"], profile.inputs["Object"])
    sweep = nodes.new("GeometryNodeCurveToMesh")
    links.new(inputs.outputs["Geometry"], sweep.inputs["Curve"])
    links.new(profile.outputs["Geometry"], sweep.inputs["Profile Curve"])
    geometry = nodes.new("GeometryNodeJoinGeometry")
    links.new(inputs.outputs["Geometry"], geometry.inputs["Geometry"])
    links.new(sweep.outputs["Mesh"], geometry.inputs["Geometry"])

    body = nodes.new("GeometryNodeObjectInfo")
    body.transform_space = "RELATIVE"
    links.new(inputs.outputs["Body"], body.inputs["Object"])
    position = nodes.new("GeometryNodeInputPosition")
    separate = nodes.new("ShaderNodeSeparateXYZ")
    links.new(position.outputs["Position"], separate.inputs["Vector"])
    projected = nodes.new("ShaderNodeCombineXYZ")
    links.new(separate.outputs["X"], projected.inputs["X"])
    links.new(separate.outputs["Y"], projected.inputs["Y"])
    projected.inputs["Z"].default_value = -1.0
    set_position = nodes.new("GeometryNodeSetPosition")
    links.new(body.outputs["Geometry"], set_position.inputs["Geometry"])
    links.new(projected.outputs["Vector"], set_position.inputs["Position"])
    normal = nodes.new("GeometryNodeInputNormal")
    normal_components = nodes.new("ShaderNodeSeparateXYZ")
    links.new(normal.outputs["Normal"], normal_components.inputs["Vector"])
    reversed_face = nodes.new("ShaderNodeMath")
    reversed_face.operation = "LESS_THAN"
    links.new(normal_components.outputs["Z"], reversed_face.inputs[0])
    flip_faces = nodes.new("GeometryNodeFlipFaces")
    links.new(set_position.outputs["Geometry"], flip_faces.inputs["Mesh"])
    links.new(reversed_face.outputs["Value"], flip_faces.inputs["Selection"])
    extrude = nodes.new("GeometryNodeExtrudeMesh")
    extrude.mode = "FACES"
    extrude.inputs["Individual"].default_value = False
    extrusion = nodes.new("ShaderNodeCombineXYZ")
    extrusion.inputs["Z"].default_value = 2.0
    links.new(extrusion.outputs["Vector"], extrude.inputs["Offset"])
    links.new(flip_faces.outputs["Mesh"], extrude.inputs["Mesh"])

    intersect = nodes.new("GeometryNodeMeshBoolean")
    intersect.operation = "INTERSECT"
    intersect.solver = "EXACT"
    links.new(geometry.outputs["Geometry"], intersect.inputs["Mesh"])
    links.new(extrude.outputs["Mesh"], intersect.inputs["Mesh"])
    # Domain Size crashes on geometry without a mesh component in Blender 5.1.
    sentinel = nodes.new("GeometryNodeMeshLine")
    sentinel.inputs["Count"].default_value = 1
    sized_geometry = nodes.new("GeometryNodeJoinGeometry")
    links.new(geometry.outputs["Geometry"], sized_geometry.inputs["Geometry"])
    links.new(sentinel.outputs["Mesh"], sized_geometry.inputs["Geometry"])
    size = nodes.new("GeometryNodeAttributeDomainSize")
    size.component = "MESH"
    links.new(sized_geometry.outputs["Geometry"], size.inputs["Geometry"])
    has_faces = nodes.new("ShaderNodeMath")
    has_faces.operation = "GREATER_THAN"
    has_faces.inputs[1].default_value = 0.0
    links.new(size.outputs["Face Count"], has_faces.inputs[0])
    # With no border faces, Blender's Boolean would return the body volume.
    switch = nodes.new("GeometryNodeSwitch")
    switch.input_type = "GEOMETRY"
    links.new(has_faces.outputs["Value"], switch.inputs["Switch"])
    links.new(intersect.outputs["Mesh"], switch.inputs["True"])
    links.new(switch.outputs["Output"], output.inputs["Geometry"])
    return group


def _is_containment_modifier(modifier: bpy.types.Modifier) -> bool:
    return modifier.type == "NODES" and modifier.node_group is not None and modifier.node_group.get(_GROUP_TAG) == 1


def _modifier(obj: bpy.types.Object) -> bpy.types.NodesModifier | None:
    return next((modifier for modifier in obj.modifiers if _is_containment_modifier(modifier)), None)


def _parts(boundary: CurveLoop) -> Iterator[Curve | Endcap]:
    yield from boundary.curves
    yield from boundary._joints
    for curve in boundary.curves:
        yield from (attachment for attachment in curve._attachments() if isinstance(attachment, Endcap))


def _set_containment(
    obj: bpy.types.Object, body: bpy.types.Object, group: bpy.types.GeometryNodeTree
) -> bpy.types.NodesModifier:
    modifier = _modifier(obj)
    if modifier is None:
        modifier = obj.modifiers.new(_MODIFIER_NAME, "NODES")
    modifier.node_group = group
    modifier[_socket_identifier(group, "Body")] = body
    modifier[_socket_identifier(group, "Profile")] = obj.data.bevel_object if obj.type == "CURVE" else None
    if _SAFE_BIAS in modifier:
        del modifier[_SAFE_BIAS]
    modifier.show_viewport = True
    modifier.show_render = True
    return modifier


def update_containment(curve: Curve) -> None:
    """Update clipping visibility after a curve's width or bias changes.

    Args:
        curve: The curve whose containment modifier should be updated.
    """
    modifier = _modifier(curve.object)
    if modifier is not None and _SAFE_BIAS in modifier:
        enabled = curve.bias != cast(int, modifier[_SAFE_BIAS]) or curve.width <= 0
        if modifier.show_viewport != enabled:
            modifier.show_viewport = enabled
        if modifier.show_render != enabled:
            modifier.show_render = enabled


def invalidate_containment(curve: Curve) -> None:
    """Restore clipping after geometry changes invalidate safe-bias classification.

    Args:
        curve: The curve whose containment modifier should be invalidated.
    """
    parts = [curve]
    if isinstance(curve.parent, CurveLoop) and curve in curve.parent.curves:
        curves = curve.parent.curves
        index = curves.index(curve)
        parts = [curves[index - 1], curve, curves[(index + 1) % len(curves)]]
    for part in parts:
        modifier = _modifier(part.object)
        if modifier is not None and _SAFE_BIAS in modifier:
            del modifier[_SAFE_BIAS]
            modifier.show_viewport = True
            modifier.show_render = True


def _unconstrained_world_matrix(obj: bpy.types.Object) -> Matrix | None:
    matrix = obj.matrix_basis.copy()
    while True:
        if obj.constraints:
            return None
        if obj.parent is None:
            return matrix
        if obj.parent_type != "OBJECT":
            return None
        matrix = obj.parent.matrix_basis @ obj.matrix_parent_inverse @ matrix
        obj = obj.parent


def _boundary_side(
    mesh: bpy.types.Mesh, anchors: list[Vector], first_sample: Vector, first_tangent: Vector
) -> int | None:
    """Find the filled side of the mesh boundary in the order of the anchors."""
    mesh.calc_loop_triangles()
    edges: dict[tuple[int, int], list[int]] = {}
    for triangle in mesh.loop_triangles:
        a, b, c = triangle.vertices
        for start, end, opposite in ((a, b, c), (b, c, a), (c, a, b)):
            edges.setdefault((min(start, end), max(start, end)), []).append(opposite)
    boundary_edges = {edge: faces[0] for edge, faces in edges.items() if len(faces) == 1}
    neighbors: dict[int, list[int]] = {}
    for a, b in boundary_edges:
        neighbors.setdefault(a, []).append(b)
        neighbors.setdefault(b, []).append(a)

    vertices = mesh.vertices
    indices: list[int] = []
    for anchor in anchors:
        matches = [
            i for i in neighbors if abs(vertices[i].co.x - anchor.x) < 1e-6 and abs(vertices[i].co.y - anchor.y) < 1e-6
        ]
        if len(matches) != 1:
            return None
        indices.append(matches[0])
    if not indices or len(set(indices)) != len(indices) or len(neighbors[indices[0]]) != 2:
        return None

    start = indices[0]
    anchor_set = set(indices)
    candidates: list[tuple[float, int]] = []
    for first in neighbors[start]:
        ring = [start]
        visited = {start}
        previous, current = start, first
        while current != start:
            if current in visited or len(neighbors.get(current, ())) != 2:
                return None
            ring.append(current)
            visited.add(current)
            adjacent = neighbors[current]
            previous, current = current, adjacent[0] if adjacent[1] == previous else adjacent[1]
        if [index for index in ring if index in anchor_set] != indices:
            continue
        a, b = ring[:2]
        opposite = boundary_edges[(min(a, b), max(a, b))]
        side = (vertices[b].co - vertices[a].co).cross(vertices[opposite].co - vertices[a].co).z
        if side == 0:
            return None
        if len(indices) >= 3:
            return 1 if side > 0 else -1
        # A tangent or interior sample disambiguates one- and two-curve loops.
        if len(indices) == 1:
            edge = (vertices[b].co - vertices[a].co).xy.normalized()
            score = -edge.dot(first_tangent.xy.normalized())
        else:
            end = ring.index(indices[1])
            distances: list[float] = []
            for a, b in zip(ring[:end], ring[1 : end + 1]):
                start_point, end_point = vertices[a].co.xy, vertices[b].co.xy
                edge = end_point - start_point
                if not edge.length_squared:
                    return None
                fraction = max(0.0, min(1.0, (first_sample.xy - start_point).dot(edge) / edge.length_squared))
                distances.append((first_sample.xy - start_point - fraction * edge).length_squared)
            score = min(distances)
        candidates.append((score, 1 if side > 0 else -1))
    if len(candidates) == 2 and abs(candidates[0][0] - candidates[1][0]) > 1e-12:
        return min(candidates)[1]
    return None


def _endpoint_tangent(points: tuple[Vector, Vector, Vector, Vector], *, end: bool) -> Vector | None:
    p0, h0, h1, p1 = points
    candidates = (p1 - h1, p1 - h0, p1 - p0) if end else (h0 - p0, h1 - p0, p1 - p0)
    return next((candidate for candidate in candidates if candidate.x != 0 or candidate.y != 0), None)


def _safe_segments(boundary: CurveLoop, body: Mesh) -> dict[Curve, int]:
    """Identify segments without an acute interior corner at either end."""
    curves = boundary.curves
    if not curves or body.object.modifiers or body.object.data.shape_keys:
        return {}
    body_matrix = _unconstrained_world_matrix(body.object)
    if body_matrix is None or body_matrix.determinant() == 0:
        return {}

    body_inverse = body_matrix.inverted()
    anchors: list[Vector] = []
    endpoints: list[Vector] = []
    tangents: list[tuple[Vector, Vector]] = []
    normals: list[tuple[Vector, Vector]] = []
    orientations: list[int] = []
    internal_corners: list[tuple[int, Vector, Vector, Vector, Vector]] = []
    first_sample = Vector()
    for i, curve in enumerate(curves):
        if not isinstance(curve, BezierSpline):
            return {}
        obj = curve.object
        matrix = _unconstrained_world_matrix(obj)
        if (
            matrix is None
            or obj.data.shape_keys
            or any(not _is_containment_modifier(modifier) for modifier in obj.modifiers)
            or len(obj.data.splines) != 1
            or len(obj.data.splines[0].bezier_points) < 2
        ):
            return {}
        relative = body_inverse @ matrix
        if any(relative[row][col] != 0 for row, col in ((0, 2), (1, 2), (2, 0), (2, 1))):
            return {}
        determinant = relative[0][0] * relative[1][1] - relative[0][1] * relative[1][0]
        if determinant == 0:
            return {}
        spline_points = obj.data.splines[0].bezier_points
        transform = relative.to_3x3()
        segment_tangents: list[tuple[Vector, Vector]] = []
        segment_normals: list[tuple[Vector, Vector]] = []
        for p0, p1 in zip(spline_points, spline_points[1:]):
            points = (p0.co.copy(), p0.handle_right.copy(), p1.handle_left.copy(), p1.co.copy())
            if any(point.z != spline_points[0].co.z for point in points):
                return {}
            start = _endpoint_tangent(points, end=False)
            end = _endpoint_tangent(points, end=True)
            if start is None or end is None:
                return {}
            segment_tangents.append((transform @ start, transform @ end))
            segment_normals.append((transform @ Vector((-start.y, start.x, 0)), transform @ Vector((-end.y, end.x, 0))))
            if not anchors and len(segment_tangents) == 1:
                first_sample = relative @ ((points[0] + 3 * points[1] + 3 * points[2] + points[3]) / 8)
        anchors.append(relative @ spline_points[0].co)
        endpoints.append(relative @ spline_points[-1].co)
        tangents.append((segment_tangents[0][0], segment_tangents[-1][1]))
        normals.append((segment_normals[0][0], segment_normals[-1][1]))
        orientations.append(1 if determinant > 0 else -1)
        for j in range(len(segment_tangents) - 1):
            internal_corners.append(
                (
                    i,
                    segment_tangents[j][1],
                    segment_tangents[j + 1][0],
                    segment_normals[j][1],
                    segment_normals[j + 1][0],
                )
            )

    if any((end - anchors[(i + 1) % len(curves)]).xy.length > 1e-6 for i, end in enumerate(endpoints)):
        return {}
    side = _boundary_side(body.object.data, anchors, first_sample, tangents[0][0])
    if side is None:
        return {}

    corners = [(i, i, incoming, outgoing, first, second) for i, incoming, outgoing, first, second in internal_corners]
    for i in range(len(curves)):
        j = (i + 1) % len(curves)
        corners.append((i, j, tangents[i][1], tangents[j][0], normals[i][1], normals[j][0]))

    risky: set[int] = set()
    for i, j, incoming, outgoing, first_normal, second_normal in corners:
        turn = incoming.cross(outgoing).z * side
        if turn == 0 and incoming.dot(outgoing) < 0:
            risky.update((i, j))
        elif turn > 0:
            # At a convex corner, an inward sweep can cross the neighboring edge.
            if outgoing.cross(first_normal).z * orientations[i] < -1e-6 * outgoing.length * first_normal.length:
                risky.add(i)
            if incoming.cross(second_normal).z * orientations[j] < -1e-6 * incoming.length * second_normal.length:
                risky.add(j)
    return {curve: -side * orientations[i] for i, curve in enumerate(curves) if i not in risky}


def contain_attachment(curve: bpy.types.Object, attachment: bpy.types.Object) -> None:
    """Apply a curve's existing containment to a newly attached endcap.

    Args:
        curve: The curve to which the endcap is attached.
        attachment: The newly attached endcap object.
    """
    if modifier := _modifier(curve):
        group = cast(bpy.types.GeometryNodeTree, modifier.node_group)
        body = cast(bpy.types.Object, modifier[_socket_identifier(group, "Body")])
        _set_containment(attachment, body, group)


def contain_curve_loop(boundary: CurveLoop, body: Mesh) -> None:
    """Constrain acute corners of a planar loop to its filled mesh.

    The mesh and the loop must represent the same planar region. The mesh is
    projected onto each curve's local XY plane, independently of its visibility.
    Width, bias, and reveal changes are evaluated by Blender's dependency graph.
    With inward bias, only segments adjoining acute interior corners are clipped.
    Smooth segments may extend beyond a flattened mesh approximation. Widths
    must remain thin relative to the body's geometric features. Loops that
    cannot be classified, joints, and attached endcaps remain clipped. Other
    bias values also retain clipping.

    Args:
        boundary: Loop whose curve segments will be clipped.
        body: Mesh defining the filled region.

    Raises:
        TypeError: If the boundary or body has the wrong type.
        ValueError: If the body has no mesh or a curve has no bevel profile.
    """
    if not isinstance(boundary, CurveLoop) or not isinstance(body, Mesh):
        raise TypeError("Containment requires a CurveLoop and a Mesh.")
    if not body._has_data() or body.object.type != "MESH" or not body.object.data.polygons:
        raise ValueError("Containment requires a filled mesh.")
    for curve in boundary.curves:
        if curve.object.type != "CURVE" or curve.object.data.bevel_object is None:
            raise ValueError("Containment requires curves with bevel profiles.")

    safe = _safe_segments(boundary, body)
    group = _containment_group()
    for part in _parts(boundary):
        modifier = _set_containment(part.object, body.object, group)
        if part in safe:
            modifier[_SAFE_BIAS] = safe[part]
            update_containment(part)


def remove_curve_containment(boundary: CurveLoop) -> None:
    """Remove containment from the loop, its joints, and its endcaps."""
    for part in _parts(boundary):
        if modifier := _modifier(part.object):
            part.object.modifiers.remove(modifier)


def retarget_containment_profile(obj: bpy.types.Object) -> None:
    """Point a copied curve's containment modifier at its copied bevel profile.

    Args:
        obj: The copied curve object whose containment modifier should be retargeted.
    """
    if modifier := _modifier(obj):
        modifier[_socket_identifier(modifier.node_group, "Profile")] = obj.data.bevel_object


def retarget_copied_body(obj: bpy.types.Object, objects: dict[bpy.types.Object, bpy.types.Object]) -> None:
    """Retarget a copied containment modifier when its body has also been copied.

    Args:
        obj: The copied curve object whose containment modifier should be retargeted.
        objects: A mapping from original objects to their copied counterparts.
    """
    if modifier := _modifier(obj):
        socket = _socket_identifier(modifier.node_group, "Body")
        if modifier[socket] in objects:
            modifier[socket] = objects[modifier[socket]]
