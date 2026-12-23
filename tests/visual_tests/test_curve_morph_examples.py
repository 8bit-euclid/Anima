"""Animated curve-morph visual test."""

from datetime import timedelta

import bpy

from anima.animation.action import Action, FCurvePreset
from anima.animation.curve_morph import CurveMorph
from anima.animation.scheduler import Scheduler
from anima.materials.material import create_color_material
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.curves import Curve
from anima.primitives.lines import Segment

Point = tuple[float, float]


def _chain(points: list[Point], *, closed: bool = False, width: float = 0.08) -> CurveChain:
    pairs = zip(points, points[1:] + points[:1]) if closed else zip(points, points[1:])
    curves: list[Curve] = [Segment(start, end) for start, end in pairs]
    return CurveLoop(curves, width=width) if closed else CurveChain(curves, width=width, create_joints=False)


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


def _leaf_to_heart() -> CurveMorph:
    leaf = CurveLoop(
        [
            BezierCurve((0, -2), (0, 1.5), control_pts=[(-2, -1), (-2, 1)]),
            BezierCurve((0, 1.5), (0, -2), control_pts=[(2, 1), (2, -1)]),
        ],
        width=0.08,
    )
    heart = CurveLoop(
        [
            BezierCurve((0, -2), (0, 0.8), control_pts=[(-2.6, 0.3), (-1.4, 2)]),
            BezierCurve((0, 0.8), (0, -2), control_pts=[(1.4, 2), (2.6, 0.3)]),
        ]
    )
    leaf.set_location(y=3)
    heart.set_location(y=-3)
    morph = CurveMorph(leaf, heart, name="LeafHeart")
    leaf.hide()
    heart.hide()
    morph.target.set_color((0.08, 0.4, 0.16))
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


def _circle_to_square() -> CurveMorph:
    radius = 1.6
    k = 0.5522847498307936
    circle = CurveLoop(
        [
            BezierCurve((radius, 0), (0, radius), control_pts=[(radius, k * radius), (k * radius, radius)]),
            BezierCurve((0, radius), (-radius, 0), control_pts=[(-k * radius, radius), (-radius, k * radius)]),
            BezierCurve((-radius, 0), (0, -radius), control_pts=[(-radius, -k * radius), (-k * radius, -radius)]),
            BezierCurve((0, -radius), (radius, 0), control_pts=[(k * radius, -radius), (radius, -k * radius)]),
        ],
        width=0.08,
    )
    square = _chain([(-radius, -radius), (radius, -radius), (radius, radius), (-radius, radius)], closed=True)
    circle.set_location(y=3)
    square.set_location(y=-3)
    morph = CurveMorph(circle, square, name="CircleSquare")
    circle.hide()
    square.hide()
    morph.target.set_palette_color("byrne_euclid", "red1")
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
