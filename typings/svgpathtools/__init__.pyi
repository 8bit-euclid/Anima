from collections.abc import Iterator
from os import PathLike
from typing import Any, Literal, overload

class Line:
    def __init__(self, start: complex, end: complex) -> None: ...

    start: complex
    end: complex

class CubicBezier:
    def __init__(
        self,
        start: complex,
        control1: complex,
        control2: complex,
        end: complex,
    ) -> None: ...

    start: complex
    end: complex
    control1: complex
    control2: complex

class Arc:
    def __init__(
        self,
        start: complex,
        radius: complex,
        rotation: float,
        large_arc: bool,
        sweep: bool,
        end: complex,
        autoscale_radius: bool = True,
    ) -> None: ...

    start: complex
    end: complex

class QuadraticBezier:
    def __init__(self, start: complex, control: complex, end: complex) -> None: ...

    start: complex
    end: complex
    control: complex

PathSegment = Line | CubicBezier | Arc | QuadraticBezier

class Path:
    def __init__(self, *segments: Any, **kwargs: Any) -> None: ...
    def __iter__(self) -> Iterator[PathSegment]: ...
    def __reversed__(self) -> Iterator[PathSegment]: ...
    def isclosed(self) -> bool: ...
    def bbox(self) -> tuple[float, float, float, float]: ...
    def continuous_subpaths(self) -> list[Path]: ...
    def translated(self, z0: complex) -> Path: ...

@overload
def svg2paths(
    svg_file_location: str | PathLike[str],
    return_svg_attributes: Literal[False] = False,
    convert_circles_to_paths: bool = True,
    convert_ellipses_to_paths: bool = True,
    convert_lines_to_paths: bool = True,
    convert_polylines_to_paths: bool = True,
    convert_polygons_to_paths: bool = True,
    convert_rectangles_to_paths: bool = True,
) -> tuple[list[Path], list[dict[str, str]]]: ...
@overload
def svg2paths(
    svg_file_location: str | PathLike[str],
    return_svg_attributes: Literal[True],
    convert_circles_to_paths: bool = True,
    convert_ellipses_to_paths: bool = True,
    convert_lines_to_paths: bool = True,
    convert_polylines_to_paths: bool = True,
    convert_polygons_to_paths: bool = True,
    convert_rectangles_to_paths: bool = True,
) -> tuple[list[Path], list[dict[str, str]], dict[str, str]]: ...
@overload
def svg2paths(
    svg_file_location: str | PathLike[str],
    return_svg_attributes: bool,
    convert_circles_to_paths: bool = True,
    convert_ellipses_to_paths: bool = True,
    convert_lines_to_paths: bool = True,
    convert_polylines_to_paths: bool = True,
    convert_polygons_to_paths: bool = True,
    convert_rectangles_to_paths: bool = True,
) -> tuple[list[Path], list[dict[str, str]]] | tuple[list[Path], list[dict[str, str]], dict[str, str]]: ...
def parse_path(pathdef: str) -> Path: ...
