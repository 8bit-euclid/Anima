"""Fit supported Anima curves with certified geometric error."""

import bpy

from anima.animation.curve_morph import _control_segments
from anima.primitives.chains import CurveLoop
from anima.primitives.curves import Curve
from anima.utils.smooth_curve_fit import DEFAULT_TOLERANCE, FittedCurve, fit_curve as _fit_segments


def fit_curve(curve: Curve, *, tolerance: float = DEFAULT_TOLERANCE) -> FittedCurve:
    """Snapshot and fit a supported Anima curve in world XY coordinates.

    The result is mathematical geometry, not a Blender curve or a certified
    morph. Unsupported wrappers, transforms and ambiguous inputs are rejected.

    Args:
        curve: A supported open Bézier curve, chain, or closed loop.
        tolerance: Positive maximum error in world-coordinate units.

    Returns:
        Fitted rational cubics and their certified squared error bound.

    Raises:
        TypeError: If the input curve type is unsupported.
        ValueError: If the input or fitting tolerance is invalid, or fitting cannot be certified.
    """
    bpy.context.view_layer.update()
    closed = isinstance(curve, CurveLoop)
    segments, _ = _control_segments(curve, closed=closed)
    return _fit_segments(segments, closed=closed, tolerance=tolerance)
