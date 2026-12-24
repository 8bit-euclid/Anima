"""Animated curve and filled-region morph visual test."""

import math
from datetime import timedelta

import bpy
import svgpathtools as svgtools

from anima.animation.action import Action, FCurvePreset
from anima.animation.curve_morph import CurveMorph
from anima.animation.region_morph import RegionMorph
from anima.animation.scheduler import Scheduler
from anima.animation.smooth_region_morph import SmoothRegionMorph
from anima.latex.glyph_body import GlyphBody, MeshQuality
from anima.materials.material import create_color_material
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.curves import Curve
from anima.primitives.lines import Segment
from anima.primitives.region import FilledRegion

Point = tuple[float, float]
_ANGLE_DEGREES = 10.0


def _chain(points: list[Point], *, width: float = 0.08) -> CurveChain:
    curves: list[Curve] = [Segment(start, end) for start, end in zip(points, points[1:])]
    return CurveChain(curves, width=width, create_joints=False)


def _region(path: str, y: float, colour: tuple[float, float, float]) -> FilledRegion:
    outline = svgtools.parse_path(path).translated(complex(0, -y))
    loops = tuple(CurveLoop.from_svg_path(subpath, width=0.08) for subpath in outline.continuous_subpaths())
    fill = GlyphBody(outline, mesh_quality=MeshQuality(max_turning_angle=_ANGLE_DEGREES))
    for boundary in loops:
        boundary.set_color((0.03, 0.03, 0.03))
    fill.set_color(colour)
    return FilledRegion(loops[0], fill, loops[1:])


def _filled_morph(source: FilledRegion, destination: FilledRegion, name: str) -> RegionMorph:
    morph = RegionMorph(source, destination, max_turning_angle=math.radians(_ANGLE_DEGREES), name=name)
    for region in (source, destination):
        region.boundary.hide()
        for hole in region.holes:
            hole.hide()
        region.fill.hide()
    return morph


def _label(text: str, x: float, y: float, size: float) -> None:
    data = bpy.data.curves.new(f"{text}_label", type="FONT")
    data.body = text
    data.size = size
    data.align_x = "CENTER"
    obj = bpy.data.objects.new(f"{text}_label", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (x, y, 0.05)
    obj.visible_shadow = False
    data.materials.append(create_color_material("curve_morph_label", (0.03, 0.03, 0.03), emission_strength=1))


def _leaf_to_heart() -> RegionMorph:
    colour = (0.08, 0.4, 0.16)
    leaf = _region(
        "M 0,2 C -2,1 -2,-1 0,-1.5 C 2,-1 2,1 0,2 Z",
        3,
        colour,
    )
    heart = _region(
        "M 0,2 C -2.6,-0.3 -1.4,-2 0,-0.8 C 1.4,-2 2.6,-0.3 0,2 Z",
        -3,
        colour,
    )
    morph = _filled_morph(leaf, heart, "LeafHeart")
    morph.target.set_scale(0.8, 0.8, 1)
    morph.target.set_location(x=-6.5, y=0.25)
    return morph


def _landscape_to_city() -> CurveMorph:
    mountains = [
        (-5, 0),
        (-4.4, 0.4),
        (-4, 1.5),
        (-3.2, 0.7),
        (-2.2, 2.7),
        (-1.4, 1.4),
        (-0.5, 2),
        (0.5, 0.7),
        (1.5, 2.4),
        (2.5, 1.2),
        (3.4, 1.9),
        (3.8, 0.7),
        (4.4, 0.3),
        (5, 0),
    ]
    city = [
        (-5, 0),
        (-4.4, 0),
        (-4.4, 1.2),
        (-3.2, 1.2),
        (-3.2, 0.3),
        (-1.4, 0.3),
        (-1.4, 2),
        (0.5, 2),
        (0.5, 0.4),
        (2.5, 0.4),
        (2.5, 1.5),
        (4.4, 1.5),
        (4.4, 0),
        (5, 0),
    ]
    source, destination = _chain(mountains, width=0.14), _chain(city)
    source.set_location(y=4.5)
    destination.set_location(y=-4.5)
    morph = CurveMorph(source, destination, name="LandscapeCity")
    source.hide()
    destination.hide()
    morph.target.set_palette_color("byrne_euclid", "blue1")
    morph.target.set_scale(0.55, 0.55, 1)
    morph.target.set_location(y=-0.6)
    return morph


def _circle_to_square() -> RegionMorph:
    radius = 1.6
    k = 0.5522847498307936
    handle = k * radius
    colour = (0.7, 0.08, 0.08)
    circle = _region(
        f"M {radius},0 C {radius},{-handle} {handle},{-radius} 0,{-radius} "
        f"C {-handle},{-radius} {-radius},{-handle} {-radius},0 "
        f"C {-radius},{handle} {-handle},{radius} 0,{radius} "
        f"C {handle},{radius} {radius},{handle} {radius},0 Z",
        3,
        colour,
    )
    square = _region(
        f"M {-radius},{radius} L {radius},{radius} {radius},{-radius} {-radius},{-radius} Z",
        -3,
        colour,
    )
    morph = _filled_morph(circle, square, "CircleSquare")
    morph.target.set_scale(0.8, 0.8, 1)
    morph.target.set_location(x=6.5)
    return morph


def test_curve_morph_examples(duration: timedelta) -> None:
    """Animate three synchronised morphs forwards and backwards."""
    _label("Curve morphs: forward and reverse", 0, 4.55, 0.55)
    for text, x in (("Leaf / heart", -6.5), ("Landscape / city", 0), ("Circle / square", 6.5)):
        _label(text, x, -4.5, 0.4)

    morphs = (_leaf_to_heart(), _landscape_to_city(), _circle_to_square())
    scheduler = Scheduler()
    hold = duration / 20
    travel = (duration - 3 * hold) / 2
    scheduler.wait(hold)
    scheduler.add_actions(*(Action(morph, travel, preset=FCurvePreset.LINEAR) for morph in morphs))
    scheduler.wait(hold)
    scheduler.add_actions(*(Action(morph, travel, value_range=(1, 0), preset=FCurvePreset.LINEAR) for morph in morphs))
    scheduler.wait(hold)


def _polygonal_holed_region_morph() -> RegionMorph:
    colour = (0.08, 0.3, 0.65)
    source = _region(
        "M -3,-1.5 L 3,-1.5 3,1.5 -3,1.5 Z M -2,-0.5 L -1,-0.5 -1,0.5 -2,0.5 Z M 0.5,-0.75 L 2,-0.75 2,0.75 0.5,0.75 Z",
        3,
        colour,
    )
    destination = _region(
        "M -2,-1.75 L 2,-1.75 3,0 2,1.75 -2,1.75 -3,0 Z "
        "M -2,-0.5 L -1,-0.75 -0.75,0 -1,0.75 -2,0.5 Z "
        "M 0.5,-0.5 L 1.75,-1 2,0 1.75,1 0.5,0.5 Z",
        -3,
        colour,
    )
    return _filled_morph(source, destination, "PersistentHoles")


def _smooth_holed_regions() -> tuple[FilledRegion, FilledRegion]:
    colour = (0.12, 0.4, 0.25)
    source = _region(
        "M 3.25,0 C 3.25,-0.95 2.55,-1.6 1.65,-1.6 C 0.9,-1.6 0.75,-1.15 0,-1.15 "
        "C -0.75,-1.15 -0.9,-1.65 -1.65,-1.65 C -2.55,-1.65 -3.25,-0.95 -3.25,0 "
        "C -3.25,0.95 -2.55,1.65 -1.65,1.65 C -0.9,1.65 -0.75,1.15 0,1.15 "
        "C 0.75,1.15 0.9,1.6 1.65,1.6 C 2.55,1.6 3.25,0.95 3.25,0 Z "
        "M -0.75,0 C -0.75,-0.3 -1,-0.55 -1.3,-0.55 C -1.6,-0.55 -1.85,-0.3 -1.85,0 "
        "C -1.85,0.3 -1.6,0.55 -1.3,0.55 C -1,0.55 -0.75,0.3 -0.75,0 Z "
        "M 2.05,0 C 2.05,-0.41 1.71,-0.75 1.3,-0.75 C 0.89,-0.75 0.55,-0.41 0.55,0 "
        "C 0.55,0.41 0.89,0.75 1.3,0.75 C 1.71,0.75 2.05,0.41 2.05,0 Z",
        3,
        colour,
    )
    destination = _region(
        "M -3.1,0 C -3.1,-1.2 -2.75,-1.85 -1.9,-1.85 C -0.7,-1.85 1.25,-1.05 2.5,-0.55 "
        "C 3.05,-0.33 3.25,-0.2 3.25,0 C 3.25,0.2 3.05,0.33 2.5,0.55 "
        "C 1.25,1.05 -0.7,1.85 -1.9,1.85 C -2.75,1.85 -3.1,1.2 -3.1,0 Z "
        "M -0.5,0 C -0.5,-0.44 -0.86,-0.8 -1.3,-0.8 C -1.74,-0.8 -2.1,-0.44 -2.1,0 "
        "C -2.1,0.44 -1.74,0.8 -1.3,0.8 C -0.86,0.8 -0.5,0.44 -0.5,0 Z "
        "M 1.75,0 C 1.75,-0.25 1.55,-0.45 1.3,-0.45 C 1.05,-0.45 0.85,-0.25 0.85,0 "
        "C 0.85,0.25 1.05,0.45 1.3,0.45 C 1.55,0.45 1.75,0.25 1.75,0 Z",
        -3,
        colour,
    )
    return source, destination


def _smooth_holed_region_morph() -> RegionMorph:
    source, destination = _smooth_holed_regions()
    return _filled_morph(source, destination, "SmoothPersistentHoles")


def test_holed_region_morphs(duration: timedelta) -> None:
    """Animate polygonal and smooth regions with persistent holes side by side."""
    morphs = (_polygonal_holed_region_morph(), _smooth_holed_region_morph())
    for morph, x in zip(morphs, (-5, 5)):
        morph.target.set_location(x=x)
    _label("Polygonal contours", -5, 5, 0.45)
    _label("Smooth contours", 5, 5, 0.45)
    scheduler = Scheduler()
    hold = duration / 20
    travel = (duration - 3 * hold) / 2
    scheduler.wait(hold)
    scheduler.add_actions(*(Action(morph, travel, preset=FCurvePreset.LINEAR) for morph in morphs))
    scheduler.wait(hold)
    scheduler.add_actions(*(Action(morph, travel, value_range=(1, 0), preset=FCurvePreset.LINEAR) for morph in morphs))
    scheduler.wait(hold)


def test_smooth_region_morph_comparison(duration: timedelta) -> None:
    """Compare the existing and experimental smooth-region morphs."""
    source, destination = _smooth_holed_regions()
    smooth = SmoothRegionMorph(
        source, destination, input_max_turning_angle=math.radians(_ANGLE_DEGREES), name="CertifiedSmooth"
    )
    polygonal = _filled_morph(source, destination, "ExistingPolyline")
    for morph, x in ((polygonal, -5), (smooth, 5)):
        morph.target.set_location(x=x)
    _label("Existing polyline", -5, 5, 0.45)
    _label("Smooth prototype", 5, 5, 0.45)
    scheduler = Scheduler()
    hold = duration / 20
    travel = (duration - 3 * hold) / 2
    scheduler.wait(hold)
    scheduler.add_actions(*(Action(morph, travel, preset=FCurvePreset.LINEAR) for morph in (polygonal, smooth)))
    scheduler.wait(hold)
    scheduler.add_actions(
        *(Action(morph, travel, value_range=(1, 0), preset=FCurvePreset.LINEAR) for morph in (polygonal, smooth))
    )
    scheduler.wait(hold)
