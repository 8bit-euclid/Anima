"""Characterization tests for `CurveChain` parameter propagation (`param_0` / `param_1`)."""

import copy
import random

import bpy
import pytest
from svgpathtools import Line, Path

from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.lines import Segment
from tests.utils.test_utils import create_rect_path

TOL = 1e-6


def make_chain(create_joints: bool = False) -> CurveChain:
    """Build a 3-segment chain of unit-length segments."""
    curves = [Segment((0, 0), (1, 0)), Segment((1, 0), (1, 1)), Segment((1, 1), (2, 1))]
    return CurveChain(curves, create_joints=create_joints, width=0.1)


def make_uneven_chain(width: float = 0.1, bias: float = 0.0, create_joints: bool = True) -> CurveChain:
    """Build a 3-segment chain with lengths 1, 2 and 3."""
    curves = [Segment((0, 0), (1, 0)), Segment((1, 0), (1, 2)), Segment((1, 2), (4, 2))]
    return CurveChain(curves, width=width, bias=bias, create_joints=create_joints)


def make_loop() -> CurveLoop:
    """Build a square loop from four unit-length segments."""
    curves = [
        Segment((0, 0), (1, 0)),
        Segment((1, 0), (1, 1)),
        Segment((1, 1), (0, 1)),
        Segment((0, 1), (0, 0)),
    ]
    return CurveLoop(curves, create_joints=False, width=0.1)


def make_loop_with_joints() -> CurveLoop:
    """Build a square loop with a joint at every corner, including the closure."""
    curves = [
        Segment((0, 0), (1, 0)),
        Segment((1, 0), (1, 1)),
        Segment((1, 1), (0, 1)),
        Segment((0, 1), (0, 0)),
    ]
    return CurveLoop(curves, create_joints=True, width=0.1)


def bevel_factors(chain: CurveChain, end_idx: int) -> list[float]:
    """Return the Blender bevel factor of each segment (joints are meshes and have none)."""
    attr = f"bevel_factor_{'end' if end_idx else 'start'}"
    return [getattr(c.object.data, attr) for c in chain.curves]


def test_loop_refreshes_unchanged_local_reveal_after_geometry_edit():
    curve = BezierCurve((0, 0), (1, 0))
    loop = CurveLoop([curve, Segment((1, 0), (1, 1)), Segment((1, 1), (0, 1)), Segment((0, 1), (0, 0))])
    loop.param_1 = 0.5 * curve._length / sum(part._length for part in loop.curves)
    curve.set_handle_0((0.2, 1.0))
    loop.param_1 = 0.5 * curve._length / sum(part._length for part in loop.curves)

    reference = BezierCurve((0, 0), (1, 0))
    reference.set_handle_0((0.2, 1.0))
    reference.param_1 = 0.5
    assert curve.param_1 == 0.5
    assert reference.object.data.bevel_factor_end != pytest.approx(0.5)
    assert curve.object.data.bevel_factor_end == pytest.approx(reference.object.data.bevel_factor_end)


def child_params(chain: CurveChain, end_idx: int) -> list[float]:
    return [getattr(c, f"_param_{end_idx}") for c in chain._all_entities]


def expected_unit_bevels(param: float, n: int = 3) -> list[float]:
    """Per-segment bevel factors for a joint-free chain of n equal-length segments."""
    return [min(max(param * n - i, 0.0), 1.0) for i in range(n)]


JUMPS = [0.5, 1.0, 0.0, 0.9, 0.2, 1.0, 0.0, 1 / 3, 2 / 3, 0.34, 0.0, 0.66, 0.1]


class TestChainParamPropagation:
    @pytest.mark.parametrize("end_idx", [0, 1])
    def test_arbitrary_jumps_without_joints(self, end_idx):
        """Forward, backward and non-adjacent jumps all give the exact per-curve bevel factors."""
        chain = make_chain()
        for p in JUMPS:
            getattr(chain, f"set_param_{end_idx}")(p)
            assert bevel_factors(chain, end_idx) == pytest.approx(expected_unit_bevels(p), abs=TOL)

    @pytest.mark.parametrize("p", [0.0, 1 / 3, 2 / 3, 1.0])
    def test_curve_boundaries(self, p):
        """Parameters exactly on a curve boundary settle each curve at 0 or 1 (no stale partial values)."""
        chain = make_chain()
        chain.param_1 = 0.9  # Start from a different state so the sweep has work to do.
        chain.param_1 = p
        assert bevel_factors(chain, 1) == pytest.approx(expected_unit_bevels(p), abs=TOL)

    @pytest.mark.parametrize("create_joints", [False, True])
    @pytest.mark.parametrize("end_idx", [0, 1])
    def test_result_is_independent_of_history(self, create_joints, end_idx):
        """Reaching a parameter via any sequence of jumps equals setting it on a fresh chain."""
        rng = random.Random(0)
        chain = make_chain(create_joints)
        chain.debug_on()  # Also exercises validate_param_state() after every change.
        for _ in range(40):
            p = rng.choice([0.0, 1.0, 1 / 3, 2 / 3, rng.random()])
            getattr(chain, f"set_param_{end_idx}")(p)

            fresh = make_chain(create_joints)
            getattr(fresh, f"set_param_{end_idx}")(p)
            assert child_params(chain, end_idx) == pytest.approx(child_params(fresh, end_idx), abs=TOL)
            assert bevel_factors(chain, end_idx) == pytest.approx(bevel_factors(fresh, end_idx), abs=TOL)

    def test_ends_are_independent(self):
        chain = make_chain()
        chain.param_0 = 0.7
        chain.param_1 = 0.9
        assert bevel_factors(chain, 0) == pytest.approx(expected_unit_bevels(0.7), abs=TOL)
        assert bevel_factors(chain, 1) == pytest.approx(expected_unit_bevels(0.9), abs=TOL)

    @pytest.mark.parametrize("create_joints", [False, True])
    @pytest.mark.parametrize("bias", [-1.0, 0.0, 1.0])
    @pytest.mark.parametrize("width_first", [False, True])
    def test_length_is_canonical_across_width_and_bias(self, create_joints, bias, width_first):
        chain = make_chain(create_joints)
        canonical_length = sum(curve._length for curve in chain.curves)

        if width_first:
            chain.width = 0.2
            chain.bias = bias
        else:
            chain.bias = bias
            chain.width = 0.2

        assert chain.length() == pytest.approx(canonical_length)
        assert sum(chain._reveal_entity_lengths) == pytest.approx(canonical_length)

    @pytest.mark.parametrize("bias", [-1.0, 0.0, 1.0])
    def test_geometric_queries_match_unjoined_path(self, bias):
        unjoined = make_uneven_chain(create_joints=False)
        joined = make_uneven_chain(create_joints=True)
        for chain in (unjoined, joined):
            chain.width = 0.2
            chain.bias = bias

        for param in (0.0, 0.1, 1 / 6, 0.25, 0.5, 0.6, 0.8, 1.0):
            assert tuple(joined.point(param)) == pytest.approx(tuple(unjoined.point(param)), abs=TOL)
            assert tuple(joined.tangent(param)) == pytest.approx(tuple(unjoined.tangent(param)), abs=TOL)
            assert tuple(joined.normal(param)) == pytest.approx(tuple(unjoined.normal(param)), abs=TOL)

    def test_profile_updates_reapply_open_chain_reveal(self):
        chain = make_uneven_chain()
        chain.param_0 = 0.05
        chain.param_1 = 0.1
        chain.debug_on()
        chain.width = 0.8
        chain.bias = -1.0
        chain.validate_param_state()

        reference = make_uneven_chain(width=0.8, bias=-1.0)
        reference.param_0 = 0.05
        reference.param_1 = 0.1
        assert child_params(chain, 0) == pytest.approx(child_params(reference, 0), abs=TOL)
        assert child_params(chain, 1) == pytest.approx(child_params(reference, 1), abs=TOL)

    def test_inverted_params_are_not_validated(self):
        """`param_0 > param_1` is accepted silently; each end is propagated independently."""
        chain = make_chain()
        chain.param_1 = 0.2
        chain.param_0 = 0.8
        assert chain.param_0 > chain.param_1
        assert bevel_factors(chain, 0) == pytest.approx(expected_unit_bevels(0.8), abs=TOL)
        assert bevel_factors(chain, 1) == pytest.approx(expected_unit_bevels(0.2), abs=TOL)

    def test_deepcopy_preserves_state(self):
        chain = make_chain(create_joints=True)
        chain.param_1 = 0.5
        clone = copy.deepcopy(chain)
        clone.validate_param_state()
        assert child_params(clone, 1) == pytest.approx(child_params(chain, 1), abs=TOL)
        clone.param_1 = 0.9  # The clone's sweep bookkeeping must still be consistent.
        clone.validate_param_state()


@pytest.mark.parametrize("end_idx", [0, 1])
def test_joint_param_update_reuses_mesh_and_matches_replacement(monkeypatch, end_idx):
    joint = make_chain(create_joints=True)._joints[0]
    reference = make_chain(create_joints=True)._joints[0]
    monkeypatch.setattr(reference, "update_mesh", reference.set_mesh)
    material = bpy.data.materials.new("pytest_joint_material")
    joint.object.data.materials.append(material)
    reference.object.data.materials.append(material)
    mesh = joint.object.data

    for param in (0.0, 0.2, 0.5, 0.8, 1.0, 0.0):
        joint._set_param(param, end_idx)
        reference._set_param(param, end_idx)
        actual = joint.object.data
        expected = reference.object.data
        assert actual == mesh
        assert [tuple(vertex.co) for vertex in actual.vertices] == pytest.approx(
            [tuple(vertex.co) for vertex in expected.vertices]
        )
        assert [tuple(face.vertices) for face in actual.polygons] == [
            tuple(face.vertices) for face in expected.polygons
        ]
        assert list(actual.materials) == [material]


@pytest.mark.parametrize("shared", [True, False])
def test_joint_param_update_preserves_shared_mesh_or_shape_keys(shared):
    joint = make_chain(create_joints=True)._joints[0]
    mesh = joint.object.data
    if shared:
        other = bpy.data.objects.new("pytest_shared_joint", mesh)
    else:
        joint.object.shape_key_add(name="Basis")
        other = None
    original_vertices = [tuple(vertex.co) for vertex in mesh.vertices]
    try:
        joint._set_param(0.5, 1)
        assert joint.object.data != mesh
        assert [tuple(vertex.co) for vertex in mesh.vertices] == original_vertices
        if shared:
            assert other.data == mesh
        else:
            assert mesh.shape_keys is not None
    finally:
        if other is not None:
            bpy.data.objects.remove(other)


class TestChainParamStateValidation:
    @pytest.mark.parametrize("create_joints", [False, True])
    def test_valid_after_construction_and_updates(self, create_joints):
        chain = make_chain(create_joints)
        chain.validate_param_state()
        for p in JUMPS:
            chain.param_1 = p
            chain.param_0 = p / 2
            chain.validate_param_state()

    def test_detects_child_modified_directly(self):
        chain = make_chain()
        chain.param_1 = 0.5
        chain.curves[0]._set_param(0, 1)
        with pytest.raises(AssertionError, match="child 0"):
            chain.validate_param_state()

    def test_reapplying_same_param_does_not_repair_state(self):
        """Documents the weakness the validator guards against: no sweep happens if the index is unchanged."""
        chain = make_chain()
        chain.param_1 = 0.5
        chain.curves[0]._set_param(0, 1)
        chain.param_1 = 0.5
        with pytest.raises(AssertionError):
            chain.validate_param_state()

    def test_debug_mode_raises_on_next_change(self):
        chain = make_chain()
        chain.param_1 = 0.5
        chain.curves[0]._set_param(0, 1)
        chain.debug_on()
        with pytest.raises(AssertionError):
            chain.param_1 = 0.6

    def test_validation_is_skipped_without_debug(self):
        chain = make_chain()
        chain.param_1 = 0.5
        chain.curves[0]._set_param(0, 1)
        chain.param_1 = 0.6  # No error: validation only runs in debug mode.

    def test_detects_stale_curve_index(self):
        chain = make_chain()
        chain.param_1 = 0.5
        chain._curve_1_idx = 0
        with pytest.raises(AssertionError, match="stored curve index"):
            chain.validate_param_state()


class TestLoopParamPropagation:
    def test_biased_joint_loop_keeps_canonical_length_and_reveal(self):
        points = [0 + 0j, 2 + 0j, 0.5 - 0.5j]
        path = Path(*(Line(points[i], points[(i + 1) % len(points)]) for i in range(len(points))))
        loop = CurveLoop.from_svg_path(path, create_joints=True)
        canonical_length = sum(curve._length for curve in loop.curves)
        loop.param_0 = 0.8
        loop.param_1 = 1.2

        visible_intervals = [(curve._param_0, curve._param_1) for curve in loop.curves]
        visible_joints = [bool(joint.object.data.polygons) for joint in loop._joints]

        loop.width = 0.2
        loop.bias = -1.0

        assert loop.length() == pytest.approx(canonical_length)
        assert sum(loop._reveal_entity_lengths) == pytest.approx(canonical_length)
        assert [(curve._param_0, curve._param_1) for curve in loop.curves] == pytest.approx(visible_intervals)
        assert [bool(joint.object.data.polygons) for joint in loop._joints] == visible_joints
        loop.validate_param_state()

    def test_loop_jumps_are_consistent(self):
        loop = CurveLoop.from_svg_path(create_rect_path(0, 0, 4, 2))
        loop.debug_on()
        rng = random.Random(1)
        for _ in range(30):
            loop.param_1 = rng.choice([0.0, 1.0, 0.25, 0.5, rng.random()])
            loop.param_0 = rng.random() * 0.2
        loop.validate_param_state()

    def test_unwrapped_params_draw_across_the_seam(self):
        loop = make_loop()

        loop.param_0 = 0.8
        loop.param_1 = 1.2

        assert loop.param_0 == 0.8
        assert loop.param_1 == 1.2
        assert child_params(loop, 0) == pytest.approx([0.0, 0.0, 0.0, 0.2], abs=TOL)
        assert child_params(loop, 1) == pytest.approx([0.8, 0.0, 0.0, 1.0], abs=TOL)
        assert [curve.object.data.bevel_factor_start for curve in loop.curves] == pytest.approx(
            [0.0, 0.0, 0.0, 0.2], abs=TOL
        )
        assert [curve.object.data.bevel_factor_end for curve in loop.curves] == pytest.approx(
            [0.8, 0.0, 0.0, 1.0], abs=TOL
        )

    def test_negative_and_multi_turn_params_wrap(self):
        loop = make_loop()

        loop.param_0 = -0.2
        loop.param_1 = 0.2
        expected_start = child_params(loop, 0)
        expected_end = child_params(loop, 1)
        assert expected_start == pytest.approx([0.0, 0.0, 0.0, 0.2], abs=TOL)
        assert expected_end == pytest.approx([0.8, 0.0, 0.0, 1.0], abs=TOL)

        loop.param_0 = 1.8
        loop.param_1 = 2.2
        assert child_params(loop, 0) == pytest.approx(expected_start, abs=TOL)
        assert child_params(loop, 1) == pytest.approx(expected_end, abs=TOL)

    def test_loop_points_wrap_and_debug_validation_tracks_wrapped_params(self):
        loop = make_loop()
        loop.debug_on()

        assert tuple(loop.point(1.25)) == pytest.approx(tuple(loop.point(0.25)))
        loop.param_0 = 0.8
        loop.param_1 = 1.2
        loop.validate_param_state()

    @pytest.mark.parametrize("bias", [-1.0, 0.0, 1.0])
    def test_loop_geometric_queries_ignore_joints_and_profile(self, bias):
        unjoined = make_loop()
        joined = make_loop_with_joints()
        for loop in (unjoined, joined):
            loop.width = 0.2
            loop.bias = bias

        for param in (-0.2, 0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.2):
            assert tuple(joined.point(param)) == pytest.approx(tuple(unjoined.point(param)), abs=TOL)
            assert tuple(joined.tangent(param)) == pytest.approx(tuple(unjoined.tangent(param)), abs=TOL)
            assert tuple(joined.normal(param)) == pytest.approx(tuple(unjoined.normal(param)), abs=TOL)

    def test_joints_are_visible_only_when_the_segment_crosses_their_corner(self):
        loop = make_loop_with_joints()

        assert len(loop._all_entities) == 2 * len(loop.curves)
        assert len(loop._joints) == len(loop.curves)

        loop.param_0 = 0.05
        loop.param_1 = 0.2
        assert [len(joint.object.data.polygons) for joint in loop._joints] == [0, 0, 0, 0]

        loop.param_1 = 0.3
        assert [len(joint.object.data.polygons) > 0 for joint in loop._joints] == [True, False, False, False]

        loop.param_0 = 0.8
        loop.param_1 = 1.2
        assert [len(joint.object.data.polygons) > 0 for joint in loop._joints] == [False, False, False, True]

        loop.param_0 = -0.2
        loop.param_1 = 0.2
        assert [len(joint.object.data.polygons) > 0 for joint in loop._joints] == [False, False, False, True]

        loop.set_width(0.2)
        assert [len(joint.object.data.polygons) > 0 for joint in loop._joints] == [False, False, False, True]
        loop.set_bias(0.0)
        assert [len(joint.object.data.polygons) > 0 for joint in loop._joints] == [False, False, False, True]
