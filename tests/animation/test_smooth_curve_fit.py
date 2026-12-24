"""Tests for fitting Anima curves as rational cubic geometry."""

import pytest
import svgpathtools as svgtools

from anima.animation.smooth_curve_fit import fit_curve
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.lines import Segment
from anima.primitives.points import Empty


def test_fits_open_curve_in_world_coordinates_without_changing_input():
    curve = BezierCurve((0, 0), (2, 0), control_pts=[(0.5, 1), (1.5, 1)])
    parent = Empty()
    parent.set_location(3, 4, 0)
    parent.add_child(curve)
    fitted = fit_curve(curve)
    assert not fitted.closed
    assert fitted.segments[0][0] == (3, 4)
    assert fitted.segments[-1][-1] == (5, 4)
    parent.set_location(30, 40, 0)
    assert fitted.segments[0][0] == (3, 4)
    assert curve.parent is parent


def test_fits_cornered_chain_and_closed_loop():
    chain = CurveChain([Segment((0, 0), (1, 0)), Segment((1, 0), (1, 1))], create_joints=False)
    fitted = fit_curve(chain)
    assert not fitted.closed and fitted.corner_indices == (1,)
    assert fitted.segments[0][-1] == fitted.segments[1][0] == (1, 0)

    path = svgtools.parse_path(
        "M 1,0 C 1,0.55 0.55,1 0,1 C -0.55,1 -1,0.55 -1,0 C -1,-0.55 -0.55,-1 0,-1 C 0.55,-1 1,-0.55 1,0 Z"
    )
    loop = CurveLoop.from_svg_path(path)
    fitted_loop = fit_curve(loop)
    assert fitted_loop.closed and not fitted_loop.corner_indices
    assert fitted_loop.segments[-1][-1] == fitted_loop.segments[0][0]


def test_rejects_unsupported_world_plane():
    with pytest.raises(ValueError, match="XY plane"):
        fit_curve(Segment((0, 0, 1), (1, 0, 1)))


def test_rejects_chain_with_joint_geometry():
    chain = CurveChain([Segment((0, 0), (1, 0)), Segment((1, 0), (1, 1))])
    with pytest.raises(ValueError, match="joints"):
        fit_curve(chain)
