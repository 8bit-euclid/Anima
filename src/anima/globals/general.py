import inspect
import math
import sys
from collections.abc import Iterable
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, TypeIs

import bpy
from mathutils import Euler as Euler, Matrix, Vector  # pyright: ignore[reportMissingModuleSource]

import anima.globals.easybpy as ebpy
from anima.utils.project import get_project_root_path

if TYPE_CHECKING:
    from anima.primitives.object import Object

VectorLike = Vector | Iterable[float]


class _ActionStrip(Protocol):
    action: bpy.types.Action | None
    strips: Iterable["_ActionStrip"]


UnitZ = Vector((0.0, 0.0, 1.0))
# Z-spacing between consecutive layers. Small enough not to visibly alter shared height/displacement
# textures, but large enough to avoid z-fighting between coplanar objects.
LAYER_SPACING = 1e-4
DEFAULT_ABSOLUTE_SMALL = 1e-7
DEFAULT_RELATIVE_SMALL = 1e-8
_MATERIAL_COPY_MEMO = object()
_MATERIAL_ACTION_COPY_MEMO = object()
_OBJECT_COPY_MEMO = object()


def clip(val: int | float, min_val: int | float, max_val: int | float) -> int | float:
    """Limit a value to the inclusive range from `min_val` to `max_val`."""
    assert min_val <= max_val, (
        f"Minimum value must be less than or equal to maximum value. {val} [{min_val}, {max_val}]"
    )
    return min(max(val, min_val), max_val)


def reciprocal(val: int | float, if_val_0: int | float = 0) -> float | int:
    """Return the reciprocal of `val`, or `if_val_0` when `val` is near zero."""
    return 1 / val if not math.isclose(val, 0) else if_val_0


def assert_2d(dim: int) -> None:
    """Assert that `dim` is 2."""
    assert dim == 2, "Can only handle 2D, currently."


def make_2d_vector(v: VectorLike = (0, 0)) -> Vector:
    """Convert a vector-like value to a two-dimensional vector."""
    return Vector(v).resized(2)


def make_3d_vector(v: VectorLike = (0, 0, 0)) -> Vector:
    """Convert a vector-like value to a three-dimensional vector."""
    return Vector(v).resized(3)


def rotate_90(vector: Vector, clockwise: bool = False) -> Vector:
    """Rotate a 2D vector by 90 degrees in the selected direction."""
    assert math.isclose(0, vector.z), "This only applies in 2D."

    x = -vector.y
    y = vector.x
    if clockwise:
        x, y = -x, -y

    return Vector((x, y, 0))


def outer_product(a: Vector | tuple[float, ...], b: Vector | tuple[float, ...]) -> Matrix:
    """Return the 3D outer product of two vector-like values."""
    A = Vector(a).resized(3)
    B = Vector(b).resized(3)
    return Matrix(
        [
            [A.x * B.x, A.x * B.y, A.x * B.z],
            [A.y * B.x, A.y * B.y, A.y * B.z],
            [A.z * B.x, A.z * B.y, A.z * B.z],
        ]
    ).to_3x3()


def are_vectors_close(
    v_1: VectorLike,
    v_2: VectorLike,
    rel_tol: float = DEFAULT_RELATIVE_SMALL,
    abs_tol: float = DEFAULT_ABSOLUTE_SMALL,
) -> bool:
    """Compare corresponding vector components using the supplied tolerances."""
    for a_1, a_2 in zip(v_1, v_2):
        if not math.isclose(a_1, a_2, rel_tol=rel_tol, abs_tol=abs_tol):
            return False
    return True


def clear_scene() -> None:
    """Delete all Blender objects and forget registered backgrounds."""
    from anima.scene.state import clear_backgrounds

    clear_backgrounds()
    bpy.data.batch_remove(ids=tuple(bpy.data.objects))


def create_mesh(
    name: str,
    verts: Iterable[VectorLike],
    faces: Iterable[Iterable[int]] | None = None,
    edges: Iterable[Iterable[int]] | None = None,
) -> bpy.types.Mesh:
    """Creates and returns a mesh with a set of vertices, faces, and edges."""
    if edges is None:
        edges = []
    if faces is None:
        faces = []
    mesh = bpy.data.meshes.new(name)  # Create a new mesh
    mesh.from_pydata(verts, edges, faces)
    mesh.update()
    return mesh


def link_object(obj: bpy.types.Object) -> None:
    """Link a Blender object to the active collection."""
    bpy.context.collection.objects.link(obj)


def add_object(
    name: str = "Object",
    data: object | None = None,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    """Create and link a Blender object, optionally with data and a parent."""
    if data is None:
        data = bpy.data.meshes.new(name=name)  # Create empty mesh
    obj = bpy.data.objects.new(name, data)
    obj.parent = parent
    link_object(obj)
    return obj


def deepcopy_object(
    obj: bpy.types.Object | None,
    name: str | None = None,
    *,
    memo: dict[int, Any] | None = None,
) -> bpy.types.Object | None:
    """Copy a Blender object along with its data and material assignments."""
    if obj is None:
        return None
    if memo is None:
        memo = {}
    material_copies: dict[bpy.types.Material, bpy.types.Material] = memo.setdefault(id(_MATERIAL_COPY_MEMO), {})
    action_copies: dict[bpy.types.Action, bpy.types.Action] = memo.setdefault(id(_MATERIAL_ACTION_COPY_MEMO), {})

    def copy_action(action: bpy.types.Action) -> bpy.types.Action:
        if action not in action_copies:
            action_copies[action] = action.copy()
        return action_copies[action]

    def copy_animation_actions(data: bpy.types.ID) -> None:
        animation = data.animation_data
        if animation is None:
            return
        if animation.action is not None:
            animation.action = copy_action(animation.action)

        def copy_strip_actions(strips: Iterable[_ActionStrip]) -> None:
            for strip in strips:
                if strip.action is not None:
                    strip.action = copy_action(strip.action)
                copy_strip_actions(strip.strips)

        for track in animation.nla_tracks:
            copy_strip_actions(track.strips)

    def copy_material(material: bpy.types.Material) -> bpy.types.Material:
        if material not in material_copies:
            from anima.materials.curve_profile import PROFILE_SOURCE

            copied = material.copy()
            material_copies[material] = copied
            copy_animation_actions(copied)
            if copied.node_tree is not None:
                copy_animation_actions(copied.node_tree)
            source = material.get(PROFILE_SOURCE)
            if isinstance(source, bpy.types.Material):
                copied[PROFILE_SOURCE] = copy_material(source)
        return material_copies[material]

    new_obj: bpy.types.Object = obj.copy()
    memo.setdefault(id(_OBJECT_COPY_MEMO), {})[obj] = new_obj
    new_obj.name = deepcopy(obj.name) if name is None else name
    if obj.data is not None:
        new_obj.data = obj.data.copy()
        if hasattr(obj.data, "materials"):
            for index, material in enumerate(obj.data.materials):
                if material is not None:
                    new_obj.data.materials[index] = copy_material(material)
        for index, slot in enumerate(obj.material_slots):
            if slot.link == "OBJECT" and slot.material is not None:
                new_obj.material_slots[index].material = copy_material(slot.material)
    link_object(new_obj)
    return new_obj


def add_empty(
    name: str = "Empty",
    location: VectorLike = (0, 0, 0),
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    """Create and link an empty Blender object at `location`."""
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "CIRCLE"
    obj.empty_display_size = 0.001
    obj.location = location
    obj.parent = parent
    link_object(obj)
    return obj


def make_active(obj: bpy.types.Object) -> None:
    """Select `obj` and make it the active Blender object."""
    bpy.context.view_layer.objects.active = obj
    deselect_all()
    obj.select_set(True)


def active_object() -> bpy.types.Object | None:
    """Return the active object in the current Blender view layer."""
    return bpy.context.view_layer.objects.active


def deselect_all() -> None:
    """Deselect all Blender objects and clear the active object."""
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = None


def hide_relationship_lines() -> None:
    """Hide relationship lines in the first 3D viewport of the current screen."""
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.overlay.show_relationship_lines = False
            break


def add_empty_hook(name: str, parent: bpy.types.Object, vertex_index: int) -> bpy.types.Modifier:
    """Create a hidden hook empty for one vertex of a Blender object."""
    hook = ebpy.add_hook(parent)
    if not isinstance(hook, bpy.types.Modifier):
        raise RuntimeError("A single Blender object produced multiple hook modifiers.")
    hook.object = add_empty(name, parent.data.vertices[vertex_index].co)
    hook.object.parent = parent
    hook.object.hide_viewport = True
    hook.object.hide_render = True
    hook.vertex_indices_set([vertex_index])
    return hook


def add_line_segment(name: str, point_0: VectorLike, point_1: VectorLike) -> bpy.types.Object:
    """Create a Blender curve object containing one straight Bezier segment."""
    # Create a new curve object
    curve_data = bpy.data.curves.new(name=name, type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.resolution_u = 1

    # Create a Bezier spline and add it to the curve
    spline = curve_data.splines.new(type="BEZIER")
    spline.bezier_points.add(count=1)
    for i, pt in enumerate([point_0, point_1]):
        spline.bezier_points[i].co = make_3d_vector(pt)

    return add_object(name, curve_data)


def add_circle(radius: float = 1, centre: VectorLike = (0, 0, 0)) -> bpy.types.Object | None:
    """Create a NURBS circle and return it as the active Blender object."""
    bpy.ops.curve.primitive_nurbs_circle_add(radius=radius, location=centre, scale=(1, 1, 1))
    return active_object()


def add_square(size: float = 1, location: VectorLike = (0, 0, 0)) -> bpy.types.Object | None:
    """Create a square plane and return it as the active Blender object."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=location)
    return active_object()


def add_rectangle(
    length: float = 1,
    width: float = 1,
    location: VectorLike = (0, 0, 0),
) -> bpy.types.Object:
    """Create a rectangle with the requested dimensions and location."""
    add_square(size=1, location=location)
    rect = active_object()
    if rect is None:
        raise RuntimeError("Blender did not create an active object for the rectangle.")
    rect.scale = (length, width, 1)
    ebpy.apply_scale(rect)
    return rect


def add_cube(size: float = 1, location: VectorLike = (0, 0, 0)) -> bpy.types.Object:
    """Create a cube and return it as the active Blender object."""
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    return active_object()


def add_cuboid(
    length: float,
    width: float,
    height: float,
    location: VectorLike = (0, 0, 0),
) -> bpy.types.Object:
    """Create a cuboid with the requested dimensions and location."""
    cube = add_cube(size=1, location=location)
    cube.scale = (length, width, height)
    ebpy.apply_scale(cube)
    return cube


def set_mode(mode: str) -> None:
    """Sets the current mode to the specified mode.

    Args:
        mode (str): The mode to set. Can be 'OBJECT', 'EDIT', etc."""
    bpy.ops.object.mode_set(mode=mode)


def set_edit_mode() -> None:
    """Sets the current mode to EDIT mode."""
    set_mode("EDIT")


def set_object_mode() -> None:
    """Sets the current mode to OBJECT mode."""
    set_mode("OBJECT")


def flip_normals_active_obj() -> None:
    """Flips the normals of the active object in edit mode."""
    set_edit_mode()
    bpy.ops.mesh.flip_normals()
    set_object_mode()


def extrude_active_obj(displacement: Vector) -> None:
    """Extrudes the active object in edit mode by the given displacement vector.

    Args:
        displacement (Vector): The vector by which to extrude the object."""
    set_edit_mode()
    bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": displacement})
    set_object_mode()


def save_as(file_name: str) -> None:
    """Saves the current Blender file with the given file name.

    Args:
        file_name (str): The name of the file to save."""
    file_path = "blend/" + file_name + ".blend"
    bpy.ops.wm.save_mainfile(filepath=file_path)


def get_pyproject_path() -> Path:
    """Find the path to the pyproject.toml file.

    Returns:
        Path: The path to the pyproject.toml file.

    Raises:
        FileNotFoundError: If the pyproject.toml file is not found in the project root.
    """
    root = get_project_root_path()
    pyproject = root / "pyproject.toml"
    if not pyproject.exists():
        raise FileNotFoundError(f"pyproject.toml not found in {root}. Ensure it exists.")
    return pyproject


def is_blender_object(obj: object) -> TypeIs[bpy.types.Object]:
    """Return whether obj is a Blender object."""
    return isinstance(obj, bpy.types.Object)


def is_animable(obj: object) -> TypeIs["Object"]:
    """Return whether obj is an Anima object."""
    from ..primitives.object import Object

    return isinstance(obj, Object)


def get_blender_object(obj: object) -> bpy.types.Object:
    """Get the Blender object from an animable object or return the object itself if it is a Blender object.

    Returns:
        The Blender object wrapped by `obj`, or `obj` itself if it is already a Blender object.

    Raises:
        Exception: If the object is neither a Blender object nor an animable object.
    """
    if is_blender_object(obj):
        return obj
    if is_animable(obj):
        return obj.object
    raise Exception(f"Unrecognised object of type {type(obj)}")


# Store the original stdout so we can restore it later
ORIGINAL_STDOUT = sys.stdout
ORIGINAL_STDERR = sys.stderr


def disable_print() -> None:
    """Disable printing by redirecting sys.stdout to None."""
    sys.stdout = None
    sys.stderr = None


def enable_print() -> None:
    """Enable printing by restoring sys.stdout to its original state."""
    sys.stdout = ORIGINAL_STDOUT
    sys.stderr = ORIGINAL_STDERR


def has_instance_variable(obj: object, name: str) -> bool:
    """Return whether `name` is a non-callable instance attribute on `obj`."""
    if not hasattr(obj, name):
        return False

    # Exclude methods and properties
    attr = getattr(obj, name)
    if inspect.isfunction(attr) or inspect.ismethod(attr) or isinstance(attr, property):
        return False

    # Ensure it's an instance variable (not a class variable)
    return name in vars(obj)
