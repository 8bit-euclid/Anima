"""A non-owning pairing of a region's outline and filled mesh."""

from dataclasses import dataclass

from anima.primitives.chains import CurveLoop
from anima.primitives.mesh import Mesh


@dataclass(frozen=True)
class FilledRegion:
    """Pair an existing closed outline with its filled mesh.

    The pairing does not reparent or otherwise modify either object. Geometry
    and styling are validated by operations that use the region.

    Attributes:
        boundary: The closed outer contour.
        fill: The mesh covering its interior.
        holes: Closed contours of the holes in the filled interior.
    """

    boundary: CurveLoop
    fill: Mesh
    holes: tuple[CurveLoop, ...] = ()
