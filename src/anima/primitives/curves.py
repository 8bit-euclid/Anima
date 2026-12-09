from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self

import bpy

from anima.globals.general import Vector, reciprocal

from .attachments import Attachment
from .object import Object

if TYPE_CHECKING:
    from anima.primitives.dashed_curves import DashedCurve

# Line widths
DEFAULT_LINE_WIDTH = 0.015
NORMAL_LINE_WIDTH = DEFAULT_LINE_WIDTH
THIN_LINE_WIDTH = 0.5 * NORMAL_LINE_WIDTH
THICK_LINE_WIDTH = 1.5 * NORMAL_LINE_WIDTH

# Dash and gap lengths
DEFAULT_DASH_LENGTH = 0.1
DEFAULT_GAP_LENGTH = 0.02


class Curve(Object):
    """
    Base class from which all curve objects will derive.

    Attributes:
        _width: The width of the curve.
        _bias: The bias of the curve.
        _param_0: The parameter value at the start of the curve.
        _param_1: The parameter value at the end of the curve.
        _attachment_0: The attachment at the start of the curve.
        _attachment_1: The attachment at the end of the curve.
        _length: The length of the curve.
        _length_inverse: The inverse length of the curve.
    """

    def __init__(
        self,
        bl_object: bpy.types.Object | None = None,
        width: float = DEFAULT_LINE_WIDTH,
        bias: float = 0.0,
        name: str = "Curve",
        **kwargs: Any,
    ) -> None:
        """Initialise the curve object.

        Args:
            bl_object: The blender object to which this curve belongs.
            width: The width of the curve.
            bias: The bias of the curve.
            name: The name of the curve.
            **kwargs: Additional keyword arguments for cooperative inheritance.
        """
        super().__init__(bl_object=bl_object, name=name, **kwargs)

        self._width = width
        self._bias = bias
        self._param_0 = 0.0
        self._param_1 = 1.0
        self._attachment_0: Attachment | None = None
        self._attachment_1: Attachment | None = None
        self._length = 0.0
        self._length_inverse = 0.0

        # Store current length (need to manually update every time geometry is changed).
        self._update_length()

    def set_param_0(self, param: float) -> Self:
        """Set the parameter value for the start of the curve. Forwards to _set_param().

        Args:
            param: The parameter value.

        Returns:
            This curve.
        """
        self._set_param(param, 0)
        return self

    def set_param_1(self, param: float) -> Self:
        """Set the parameter value for the end of the curve. Forwards to _set_param().

        Args:
            param: The parameter value.

        Returns:
            This curve.
        """
        self._set_param(param, 1)
        return self

    def set_attachment_0(self, attmnt: Attachment) -> Self:
        """Set the attachment for the start of the curve. Forwards to _set_attachment().

        Args:
            attmnt: The attachment.

        Returns:
            This curve.
        """
        self._set_attachment(attmnt, 0)
        return self

    def set_attachment_1(self, attmnt: Attachment) -> Self:
        """Set the attachment for the end of the curve. Forwards to _set_attachment().

        Args:
            attmnt: The attachment.

        Returns:
            This curve.
        """
        self._set_attachment(attmnt, 1)
        return self

    def make_dashed(
        self,
        dash_len: float = DEFAULT_DASH_LENGTH,
        gap_len: float = DEFAULT_GAP_LENGTH,
        offset: float = 0.0,
    ) -> DashedCurve:
        """Instantiates and returns the dashed version of this curve. Note: DashedCurve hides this curve.

        Args:
            dash_len: The length of the dashes.
            gap_len: The length of the gaps.
            offset: The offset of the dashes.

        Returns:
            A dashed curve that hides this curve.
        """
        from anima.primitives.dashed_curves import DashedCurve  # Avoid circular import.

        return DashedCurve(
            self,
            width=self._width,
            bias=self._bias,
            dash_len=dash_len,
            gap_len=gap_len,
            offset=offset,
            name=f"{self.name}_dashed",
        )

    def set_width_profile(
        self,
        *,
        height: Callable[[float], float] | None = None,
        opacity: Callable[[float], float] | None = None,
        samples: int = 256,
    ) -> Curve:
        """Apply sampled height and opacity functions across the curve's width.

        The input runs from 0 at the left edge to 1 at the right edge, looking
        along the curve. Width and bias changes preserve this normalized coordinate.
        Height is a signed bump height in scene units, not displaced geometry.
        Opacity multiplies the object's opacity and any texture-based coverage.
        Functions are linearly interpolated between uniformly spaced samples.
        Profiles propagate to descendant curves and endcaps. Materials shared
        with other objects retain that sharing and therefore share the profile,
        including changes made through another curve using the same material.

        Args:
            height: Height function, or None for zero height.
            opacity: Opacity function in [0, 1], or None for full opacity.
            samples: Number of uniformly spaced samples, including both edges;
                must be at least two.

        Returns:
            This curve.

        Raises:
            ValueError: If both functions are None, the sample count is invalid,
                a sample is non-finite, an opacity sample is outside [0, 1], or a
                material lacks a Principled BSDF or has an incompatible custom
                Alpha or Normal link.
        """
        from .curve_profile import set_width_profile

        set_width_profile(self, height, opacity, samples)
        return self

    def clear_width_profile(self) -> Curve:
        """Remove this curve's and its descendants' width profiles.

        Material and texture settings remain in place. Removing a profile from a
        shared material also affects other objects using that material.

        Returns:
            This curve.
        """
        from .curve_profile import clear_width_profile

        clear_width_profile(self)
        return self

    def _apply_width_profile(self, image: bpy.types.Image) -> None:
        from .curve_profile import apply_profile_material

        apply_profile_material(self, image)

    @abstractmethod
    def set_width(self, width: float) -> Self | None:
        """Set the swept profile width of the curve.

        A line segment profile is swept along the curve.

        Args:
            width: The width of the curve.
        """
        self._width = width

    @abstractmethod
    def set_bias(self, bias: float) -> Self | None:
        """Set the lateral offset of the curve's profile.

        A bias of 1 offsets the curve to the right (looking along the tangent) by half the width; -1 offsets it to
        the left by half the width.

        Args:
            bias: The bias of the curve.
        """
        self._bias = bias

    @abstractmethod
    def point(self, len_frac: float) -> Vector:
        """Compute the point at an arc-length fraction along the curve.

        Args:
            len_frac: Fraction of total arc length in [0, 1].

        Returns:
            The point on the curve.
        """
        pass

    @abstractmethod
    def tangent(self, len_frac: float, normalise: bool = False) -> Vector:
        """Compute the tangent at an arc-length fraction along the curve.

        Args:
            len_frac: Fraction of total arc length in [0, 1].
            normalise: Whether to normalise the tangent.

        Returns:
            The tangent of the curve.
        """
        pass

    @abstractmethod
    def normal(self, len_frac: float, normalise: bool = False) -> Vector:
        """Compute the normal at an arc-length fraction along the curve.

        Args:
            len_frac: Fraction of total arc length in [0, 1].
            normalise: Whether to normalise the normal.

        Returns:
            The normal of the curve.
        """
        pass

    def binormal(self, len_frac: float, normalise: bool = False) -> Vector:
        """Compute the binormal at an arc-length fraction along the curve.

        Args:
            len_frac: Fraction of total arc length in [0, 1].
            normalise: Whether to normalise the binormal.

        Returns:
            The binormal of the curve.
        """
        tang = self.tangent(len_frac, normalise)
        norm = self.normal(len_frac, normalise)
        return tang.cross(norm)

    @abstractmethod
    def length(self, len_frac: float = 1.0) -> float:
        """Compute the arc length up to a fraction of the curve's total length.

        Args:
            len_frac: Fraction of total arc length in [0, 1].

        Returns:
            The arc length in local coordinate units.
        """
        pass

    def curvature(self, t: float) -> float:
        """Compute the curvature of the curve at parameter `t`.

        Args:
            t: The parameter value.

        Raises:
            Exception: Curvature calculation is not implemented for this curve.
        """
        raise Exception(f"Cannot yet compute curvature for curve {self.name}.")

    # Property getters/setters ----------------------------------------------------------------------------- #

    @property
    def width(self) -> float:
        """Get the curve's width.

        Returns:
            The curve's width.
        """
        return self._width

    @width.setter
    def width(self, w: float):
        """Set the curve's width.

        Args:
            w: The curve's width.
        """
        self.set_width(w)

    @property
    def bias(self) -> float:
        """Get the curve's bias.

        Returns:
            The curve's bias.
        """
        return self._bias

    @bias.setter
    def bias(self, b: float):
        """Set the curve's bias.

        Args:
            b: The curve's bias.
        """
        assert -1.0 <= b <= 1.0, "The bias must be in the range [-1, 1]."
        self.set_bias(b)

    @property
    def param_0(self) -> float:
        """Get the curve's param_0.

        Returns:
            The curve's param_0.
        """
        return self._param_0

    @param_0.setter
    def param_0(self, param: float):
        """Set the curve's param_0.

        Args:
            param: The curve's param_0.
        """
        self.set_param_0(param)

    @property
    def param_1(self) -> float:
        """Get the curve's param_1.

        Returns:
            The curve's param_1.
        """
        return self._param_1

    @param_1.setter
    def param_1(self, param: float):
        """Set the curve's param_1.

        Args:
            param: The curve's param_1.
        """
        self.set_param_1(param)

    @property
    def attachment_0(self) -> Attachment | None:
        """Get the curve's attachment_0.

        Returns:
            The curve's attachment_0.
        """
        return self._attachment_0

    @attachment_0.setter
    def attachment_0(self, attmnt: Attachment):
        """Set the curve's attachment_0.

        Args:
            attmnt: The curve's attachment_0.
        """
        self.set_attachment_0(attmnt)

    @property
    def attachment_1(self) -> Attachment | None:
        """Get the curve's attachment_1.

        Returns:
            The curve's attachment_1.
        """
        return self._attachment_1

    @attachment_1.setter
    def attachment_1(self, attmnt: Attachment):
        """Set the curve's attachment_1.

        Args:
            attmnt: The curve's attachment_1.
        """
        self.set_attachment_1(attmnt)

    # Private methods -------------------------------------------------------------------------------------- #

    def _on_copy_updated(self, objects: dict[bpy.types.Object, bpy.types.Object]) -> None:
        super()._on_copy_updated(objects)
        from .curve_containment import retarget_copied_body

        retarget_copied_body(self.object, objects)

    @abstractmethod
    def _set_param(self, param: float, end_idx: int):
        """Set the parameter value for the start or end of the curve.

        Args:
            param: The parameter value.
            end_idx: The index of the end of the curve.
        """
        assert end_idx in {0, 1}, "The end index must be either 0 or 1."
        setattr(self, f"_param_{end_idx}", param)
        self._update_attachment(end_idx)

    def _set_both_params(self, param: float):
        """Set the same parameter value for both ends of the curve.

        Args:
            param: The parameter value.
        """
        self.set_param_0(param)
        self.set_param_1(param)

    def _update_param_0(self):
        """Update the parameter value for the start of the curve."""
        self.set_param_0(self._param_0)

    def _update_param_1(self):
        """Update the parameter value for the end of the curve."""
        self.set_param_1(self._param_1)

    def _set_attachment(self, attmnt: Attachment, end_idx: int):
        """Set the attachment for the start or end of the curve.

        Args:
            attmnt: The attachment.
            end_idx: The index of the end of the curve.

        Returns:
            This curve.
        """
        setattr(self, f"_attachment_{end_idx}", attmnt)
        getattr(self, f"_update_param_{end_idx}")()
        from .endcaps import Endcap
        from .joints import Joint

        if isinstance(attmnt, Endcap):
            getattr(self, f"_update_attachment_{end_idx}")()
        # A joint belongs to the pair of curves, so it is parented to their common parent instead (see Joint).
        if not isinstance(attmnt, Joint):
            self.add_child(attmnt)
            if isinstance(attmnt, Endcap):
                from .curve_containment import contain_attachment
                from .curve_profile import apply_endcap_profile

                apply_endcap_profile(self, attmnt)
                contain_attachment(self.object, attmnt.object)
        return self

    @abstractmethod
    def _update_attachment(self, end_idx: int):
        """Update the attachment at the specified end of the curve.

        Args:
            end_idx: The index of the end of the curve.
        """
        pass

    def _attachments(self) -> list[Attachment | None]:
        """Get the attachments at both ends of the curve.

        Returns:
            The attachments at both ends of the curve.
        """
        return [self._attachment_0, self._attachment_1]

    def _update_attachment_0(self):
        """Update the attachment at the start of the curve."""
        self._update_attachment(0)

    def _update_attachment_1(self):
        """Update the attachment at the end of the curve."""
        self._update_attachment(1)

    def _update_attachments(self):
        """Update the attachments at both ends of the curve."""
        self._update_attachment_0()
        self._update_attachment_1()

    def _compute_end_offset(self, end_idx: int, is_distance: bool = False) -> float:
        """Compute the offset of the attachment at the specified end of the curve.

        Args:
            end_idx: The index of the end of the curve.
            is_distance: Whether to return the offset as a distance or a parameter.

        Returns:
            The attachment offset as a distance or parameter, or zero if there is no attachment.
        """
        attmt = getattr(self, f"_attachment_{end_idx}")
        mult = self._length_inverse if not is_distance else 1
        return mult * attmt.offset_distance() if attmt is not None else 0.0

    def _compute_end_offset_0(self, is_distance: bool = False) -> float:
        """Compute the offset of the attachment at the start of the curve.

        Args:
            is_distance: Whether to return the offset as a distance or a parameter.

        Returns:
            The start attachment offset as a distance or parameter, or zero if there is no attachment.
        """
        return self._compute_end_offset(0, is_distance)

    def _compute_end_offset_1(self, is_distance: bool = False) -> float:
        """Compute the offset of the attachment at the end of the curve.

        Args:
            is_distance: Whether to return the offset as a distance or a parameter.

        Returns:
            The end attachment offset as a distance or parameter, or zero if there is no attachment.
        """
        return self._compute_end_offset(1, is_distance)

    def _compute_offset_param(self, param: float, end_idx: int) -> float:
        """Compute the offset parameter for the specified end of the curve.

        Args:
            param: The parameter value.
            end_idx: The index of the end of the curve.

        Returns:
            The parameter adjusted for attachment offsets.
        """
        # Compute end offsets.
        attmt = getattr(self, f"_attachment_{end_idx}")
        offs_0 = self._compute_end_offset(0, is_distance=False)
        offs_1 = self._compute_end_offset(1, is_distance=False)

        # If the attachment is a joint, only need to apply offset at the ends.
        from .joints import Joint

        if isinstance(attmt, Joint) and offs_0 < param < 1 - offs_1:
            offs_0 = offs_1 = 0

        return min(param + offs_0, 1.0 - offs_1) if end_idx == 0 else max(param - offs_1, offs_0)

    def _compute_offset_param_0(self, param: float) -> float:
        """Compute the offset parameter for the start of the curve.

        Args:
            param: The parameter value.

        Returns:
            The parameter adjusted for the start attachment.
        """
        return self._compute_offset_param(param, 0)

    def _compute_offset_param_1(self, param: float) -> float:
        """Compute the offset parameter for the end of the curve.

        Args:
            param: The parameter value.

        Returns:
            The parameter adjusted for the end attachment.
        """
        return self._compute_offset_param(param, 1)

    def _update_length(self):
        """Update the length and inverse length of the curve."""
        self._length = self.length()
        self._length_inverse = reciprocal(self._length)
