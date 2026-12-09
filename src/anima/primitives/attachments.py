from __future__ import annotations

from abc import abstractmethod
from typing import TYPE_CHECKING, Any

import bpy

from .object import Object

if TYPE_CHECKING:
    from .curves import Curve


class Attachment(Object):
    """
    Base class from which all attachments (joint, cap) derive.
    """

    def __init__(
        self,
        bl_object: bpy.types.Object | None = None,
        connections: list[Curve] | None = None,
        name: str = "Attachment",
        **kwargs: Any,
    ):
        super().__init__(bl_object=bl_object, name=name, **kwargs)
        self.connections = connections if connections is not None else []

    @abstractmethod
    def offset_distance(self) -> float:
        """The distance by which this attachment should be offset from the parent object."""
        pass
