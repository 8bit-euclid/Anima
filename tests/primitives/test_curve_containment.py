import bpy
import pytest
import svgpathtools as svgtools

from anima.latex.glyph import Glyph
from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveLoop
from anima.primitives.curve_bleed import apply_bleed
from anima.primitives.curve_containment import contain_curve_loop, remove_curve_containment
from anima.primitives.endcaps import RoundEndcap
from anima.primitives.group import Group
from anima.primitives.mesh import Mesh
from anima.primitives.polytopes import Triangle
from anima.utils.render import enable_gpu_devices


def _vertices(loop, body):
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    vertices = []
    for part in [*loop.curves, *loop._joints]:
        evaluated = part.object.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        if mesh is None:
            continue
        transform = body.object.matrix_world.inverted() @ evaluated.matrix_world
        vertices.extend(transform @ vertex.co for vertex in mesh.vertices)
        evaluated.to_mesh_clear()
    return vertices


def _inside_triangle(point):
    return point.y >= -1e-6 and point.y <= 2.8 * point.x + 1e-6 and point.y <= 2.8 * (2 - point.x) + 1e-6


def test_containment_clips_general_mesh_boundary_and_joints():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1, create_joints=True)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    assert any(not _inside_triangle(vertex) for vertex in _vertices(loop, body))

    contain_curve_loop(loop, body)
    vertices = _vertices(loop, body)
    assert vertices and all(_inside_triangle(vertex) for vertex in vertices)

    loop.param_1 = 0.0
    assert not _vertices(loop, body)

    loop.param_1 = 0.4
    vertices = _vertices(loop, body)
    assert vertices and all(_inside_triangle(vertex) for vertex in vertices)

    remove_curve_containment(loop)
    loop.param_1 = 1.0
    assert any(not _inside_triangle(vertex) for vertex in _vertices(loop, body))


def test_endcap_added_after_containment_is_clipped_and_released():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    contain_curve_loop(loop, body)
    curve = loop.curves[0]
    endcap = RoundEndcap(width=0.2, radius=0.1)
    curve.attachment_1 = endcap
    curve.param_1 = 0.97

    def endcap_vertices():
        bpy.context.view_layer.update()
        evaluated = endcap.object.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        vertices = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
        evaluated.to_mesh_clear()
        return vertices

    vertices = endcap_vertices()
    assert vertices and all(_inside_triangle(vertex) for vertex in vertices)
    remove_curve_containment(loop)
    assert any(not _inside_triangle(vertex) for vertex in endcap_vertices())


def test_safe_straight_boundary_clips_new_endcaps_and_copies():
    path = svgtools.parse_path("M 0,0 L 3,0 L 3,-2 L 0,-2 Z")
    loop = CurveLoop.from_svg_path(path, width=0.1, bias=-1)
    body = Mesh()
    body.set_mesh([(0, 0, 0), (3, 0, 0), (3, 2, 0), (0, 2, 0)], [(0, 1, 2, 3)])
    contain_curve_loop(loop, body)
    assert all(not curve.object.modifiers[0].show_viewport for curve in loop.curves)

    curve = loop.curves[0]
    curve.attachment_1 = RoundEndcap(width=0.1, radius=0.05)
    curve.param_1 = 0.99
    endcap = curve.attachment_1
    assert endcap.object.modifiers[0].show_viewport
    bpy.context.view_layer.update()
    evaluated = endcap.object.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    vertices = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
    evaluated.to_mesh_clear()
    assert vertices and all(-1e-6 <= vertex.x <= 3 + 1e-6 and -1e-6 <= vertex.y <= 2 + 1e-6 for vertex in vertices)

    copied_loop, copied_body = Group([loop, body]).copy().children
    body.location = (20, 0, 0)
    copied_loop.bias = 0
    vertices = _vertices(copied_loop, copied_body)
    assert vertices and all(-1e-6 <= vertex.x <= 3 + 1e-6 and -1e-6 <= vertex.y <= 2 + 1e-6 for vertex in vertices)

    apply_bleed(loop, width=0.1)
    loop.bias = 0
    assert all(not part.object.modifiers for part in [*loop.curves, endcap])


def test_editing_a_segment_restores_clipping_on_its_neighbors():
    path = svgtools.parse_path("M 0,0 L 3,0 L 3,-2 L 0,-2 Z")
    loop = CurveLoop.from_svg_path(path, width=0.1, bias=-1)
    body = Mesh()
    body.set_mesh([(0, 0, 0), (3, 0, 0), (3, 2, 0), (0, 2, 0)], [(0, 1, 2), (0, 2, 3)])
    contain_curve_loop(loop, body)
    assert all(not curve.object.modifiers[0].show_viewport for curve in loop.curves)

    loop.curves[0].set_handle_0((1, 0.2))
    assert [curve.object.modifiers[0].show_viewport for curve in loop.curves] == [True, True, False, True]


def test_acute_corner_selection_with_reflected_loop():
    path = svgtools.parse_path("M 0,0 L 4,0 L 7,-1 L 4,-2 L 0,-2 Z")
    loop = CurveLoop.from_svg_path(path, width=0.1, bias=-1)
    loop.scale = (-1, 1, 1)
    loop.location = (7, 0, 0)
    body = Mesh()
    body.set_mesh(
        [(7, 0, 0), (3, 0, 0), (0, 1, 0), (3, 2, 0), (7, 2, 0)],
        [(0, 1, 3), (1, 2, 3), (0, 3, 4)],
    )
    contain_curve_loop(loop, body)
    assert [curve.object.modifiers[0].show_viewport for curve in loop.curves] == [False, True, True, False, False]


@pytest.mark.parametrize(
    ("points", "faces", "expect_clipping"),
    [
        ([(0, 0), (3, 0), (3, 2), (0, 2), (0, 0)], [(0, 1, 2, 3)], False),
        ([(0, 0), (4, 0), (7, 1), (4, 2), (0, 2), (0, 0)], [(0, 1, 3), (1, 2, 3), (0, 3, 4)], True),
    ],
)
def test_internal_spline_corners_are_classified(points, faces, expect_clipping):
    curve = BezierSpline(points)
    for i in range(len(points)):
        curve.set_both_handle_types(i, "VECTOR")
    loop = CurveLoop([curve], width=0.1, bias=-1)
    body = Mesh()
    body.set_mesh([(x, y, 0) for x, y in points[:-1]], faces)
    contain_curve_loop(loop, body)
    assert curve.object.modifiers[0].show_viewport is expect_clipping


def test_copy_remaps_body_associated_with_general_boundary():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    contain_curve_loop(loop, body)
    group = Group([loop, body])

    copied = group.copy()
    copied_loop, copied_body = copied.children
    before = _vertices(copied_loop, copied_body)
    assert before and all(_inside_triangle(vertex) for vertex in before)

    body.location = (20, 0, 0)
    loop.width = 0.01
    after = _vertices(copied_loop, copied_body)
    assert len(after) == len(before)
    assert all(_inside_triangle(vertex) for vertex in after)


@pytest.mark.parametrize("body_first", [False, True])
def test_copy_remaps_nested_containment_and_endcaps_in_either_child_order(body_first):
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1, create_joints=True)
    loop.curves[0].attachment_1 = RoundEndcap(width=0.2, radius=0.1)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    contain_curve_loop(loop, body)
    nested_loop = Group([loop])
    children = [body, nested_loop] if body_first else [nested_loop, body]
    copied = Group(children).copy()
    copied_body, copied_nested = copied.children if body_first else reversed(copied.children)
    copied_loop = copied_nested.children[0]

    for part in [*copied_loop.curves, *copied_loop._joints, copied_loop.curves[0].attachment_1]:
        modifier = part.object.modifiers[0]
        body_socket = next(item.identifier for item in modifier.node_group.interface.items_tree if item.name == "Body")
        assert modifier[body_socket] == copied_body.object


def test_copy_update_hook_runs_after_later_sibling_is_copied():
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])

    class ObservedGroup(Group):
        def __init__(self):
            super().__init__()
            self.target_was_copied = False

        def _on_copy_updated(self, objects):
            super()._on_copy_updated(objects)
            self.target_was_copied |= body.object in objects

    observer = ObservedGroup()
    copied_observer = Group([observer, body]).copy().children[0]
    assert copied_observer.target_was_copied


def test_copy_update_hook_sees_the_copied_spline_profile():
    class ObservedSpline(BezierSpline):
        def __init__(self):
            super().__init__([(0, 0), (1, 0)])
            self.saw_copied_profile = False

        def _on_copy_updated(self, objects):
            super()._on_copy_updated(objects)
            self.saw_copied_profile |= self.object.data.bevel_object != curve.object.data.bevel_object

    curve = ObservedSpline()
    copied = curve.copy()
    assert copied.saw_copied_profile


def test_copy_keeps_containment_body_outside_copied_hierarchy():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    contain_curve_loop(loop, body)

    copied = loop.copy()
    for curve in copied.curves:
        modifier = curve.object.modifiers[0]
        body_socket = next(item.identifier for item in modifier.node_group.interface.items_tree if item.name == "Body")
        assert modifier[body_socket] == body.object


def test_reflected_body_preserves_border():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path, width=0.2, bias=-1)
    body = Triangle([(0, 0), (2, 0), (1, 2.8)])
    contain_curve_loop(loop, body)
    original = _vertices(loop, body)

    body.scale = (-1, 1, 1)
    body.location = (2, 0, 0)
    reflected = _vertices(loop, body)
    assert len(reflected) == len(original)
    assert all(_inside_triangle(vertex) for vertex in reflected)


def test_containment_rejects_empty_body():
    path = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z").reversed()
    loop = CurveLoop.from_svg_path(path)
    with pytest.raises(ValueError, match="filled mesh"):
        contain_curve_loop(loop, Mesh())


def test_containment_renders_with_hidden_body_and_opacity_cycles_gpu(tmp_path):
    try:
        enable_gpu_devices()
    except RuntimeError as error:
        pytest.skip(str(error))
    outline = svgtools.parse_path("M 0,0 L 1,-2.8 L 2,0 Z M 0.7,-0.8 L 1.3,-0.8 L 1,-1.8 Z").reversed()
    glyph = Glyph(outline, with_border=True)
    for loop in glyph.border.subpaths:
        loop.width = 0.4
    glyph.border.set_material_properties(color=(1.0, 0.2, 0.0), emission_strength=1.0, opacity=0.5)
    glyph.body.hide()

    scene = bpy.data.scenes.new("containment_render")
    camera_data = bpy.data.cameras.new("containment_camera")
    camera = bpy.data.objects.new("containment_camera", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (1.0, 1.4, 5.0)
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 4.0
    scene.camera = camera
    pending = [glyph]
    while pending:
        part = pending.pop()
        scene.collection.objects.link(part.object)
        pending.extend(part.children)
    for curve in glyph.border.curves:
        scene.collection.objects.link(curve.object.data.bevel_object)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 240
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(tmp_path / "containment.png")
    try:
        bpy.ops.render.render(scene=scene.name, write_still=True)
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        pixels = list(image.pixels)
        bpy.data.images.remove(image)

        def alpha(x, y):
            column = int((x - 1.0) / 4.0 * 240 + 120)
            row = int((y - 1.4) / 4.0 * 240 + 120)
            return pixels[4 * (row * 240 + column) + 3]

        assert alpha(1.0, 0.1) == pytest.approx(0.5, abs=0.12)
        assert alpha(1.1, 2.7) == pytest.approx(0.0, abs=0.03)
        assert alpha(1.0, 1.1) == pytest.approx(0.0, abs=0.03)
    finally:
        bpy.data.scenes.remove(scene)
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
