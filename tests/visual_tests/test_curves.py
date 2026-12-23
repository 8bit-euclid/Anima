from datetime import timedelta

from anima.animation.curve_morph import CurveMorph
from anima.animation.effects import Callback
from anima.animation.scheduler import Scheduler
from anima.diagnostics import profiler
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.bezier_spline import BezierSpline
from anima.primitives.chains import CurveChain, CurveLoop
from anima.primitives.curves import DEFAULT_LINE_WIDTH, NORMAL_LINE_WIDTH
from anima.primitives.dashed_curves import DashedCurve
from anima.primitives.endcaps import ArrowEndcap, PointEndcap, RoundEndcap
from anima.primitives.group import Group
from anima.primitives.lines import Segment
from anima.primitives.points import Point
from anima.scene.background import get_background


def test_curve_morph(duration: timedelta) -> None:
    """Morph a curved outline into a line for visual inspection."""
    source = BezierCurve((3, 3), (9, 3), control_pts=[(4, 6), (8, 6)], width=0.08)
    destination = Segment((3, 3), (9, 3))
    source.set_palette_color("byrne_euclid", "blue1")
    effect = CurveMorph(source, destination)
    source.hide()
    destination.hide()
    Scheduler().add(effect, duration, name="CurveMorph", with_previous=True)


def test_closed_curve_morph(duration: timedelta) -> None:
    """Morph an ellipse into a taller ellipse for visual inspection."""
    k = 0.5522847498307936

    def ellipse(x: float, y: float) -> CurveLoop:
        return CurveLoop(
            [
                BezierCurve((x, 0), (0, y), control_pts=[(x, k * y), (k * x, y)]),
                BezierCurve((0, y), (-x, 0), control_pts=[(-k * x, y), (-x, k * y)]),
                BezierCurve((-x, 0), (0, -y), control_pts=[(-x, -k * y), (-k * x, -y)]),
                BezierCurve((0, -y), (x, 0), control_pts=[(k * x, -y), (x, -k * y)]),
            ],
            width=0.08,
        )

    source, destination = ellipse(3, 2), ellipse(2, 3)
    effect = CurveMorph(source, destination)
    effect.target.set_palette_color("byrne_euclid", "blue1")
    source.hide()
    destination.hide()
    Scheduler().add(effect, duration, name="ClosedCurveMorph", with_previous=True)


def test_multistep_curve_morph(duration: timedelta) -> None:
    """Morph two open paths with fixed endpoints via a certified route."""
    source_points = [(0, 0), (-2, 2), (0, -4), (4, 0)]
    destination_points = [(0, 0), (3, 1), (-2, -2), (4, 0)]

    def path(points: list[tuple[int, int]]) -> CurveChain:
        return CurveChain([Segment(a, b) for a, b in zip(points, points[1:])], width=0.08, create_joints=False)

    source, destination = path(source_points), path(destination_points)
    effect = CurveMorph(source, destination)
    effect.target.set_palette_color("byrne_euclid", "blue1")
    source.hide()
    destination.hide()
    Scheduler().add(effect, duration, name="MultistepCurveMorph", with_previous=True)


def test_bezier_splines(duration: timedelta, color: str | None = None):
    root = Group(name="BezierSplines")
    bspline = BezierSpline([(0, 0), (3, 1), (7, -1)])
    # bspline = BezierSpline([(0, 0), (1, 0), (7, 0)])
    # bspline.set_width(THIN)
    # bspline.set_width(NORMAL)
    bspline.set_left_handle(2, (-2.0, 0))

    bcurve = BezierCurve((0, 0.1), (6, 0.1))
    ln = 10
    ht = 3
    bcurve.handle_0 = (ln, ht)
    bcurve.handle_1 = (-ln, ht)

    # bcurve.attachment_0 = ArrowEndcap()
    bcurve.attachment_0 = PointEndcap()
    bcurve.attachment_1 = ArrowEndcap()
    # bspline.attachment_0 = ArrowEndcap()
    bspline.attachment_0 = RoundEndcap()
    bspline.attachment_1 = ArrowEndcap()
    # crv.attachment_0 = RoundEndcap()
    # crv.attachment_1 = RoundEndcap()

    p1 = Point(name="Point1")
    p2 = Point(name="Point2")
    p1.set_palette_color("byrne_euclid", "black")
    p2.set_palette_color("byrne_euclid", "black")
    # p1['u'] = 0.0
    # dr = p1.create_driver('["u"]')
    # dr.add_input_variable('x', e, '["t"]')
    # dr.set_expression('7*x')

    bspline.bias = -1
    if color is not None:
        bspline.set_palette_color("byrne_euclid", color)
        bcurve.set_palette_color("byrne_euclid", color)
    Group([bspline, bcurve, p1, p2], name=f"{root.name}_overlays", parent=root).inherit_textures_from(
        get_background(), albedo_mode="modulate", mottling_strength=0.5, ao_strength=1
    )

    sched = Scheduler()

    def update(u):
        t1 = u
        t0 = max(0.0, t1 - 0.3)

        bcurve.param_0 = t0
        bcurve.param_1 = t1

        bspline.param_0 = t0
        bspline.param_1 = t1

        p1.location.x = bspline.point(t1).x
        p2.location.x = bcurve.point(t1).x

    sched.add_callback(update, duration=duration, name="BezierSplineProgress", with_previous=True)


def test_curve_joints(duration: timedelta, color: str | None = None):
    root = Group(name="CurveJoints")
    c1 = Segment((0.5, -1), (1, 0))
    # c1 = BezierCurve((0, -1), (1, 0))
    # c1.set_handle_0((1, 0))
    # c1.set_handle_1((-0.25, -1))
    offs = 2.0
    radi = 1.0
    c2 = Segment((1, 0), (offs, 0))
    c3 = Segment((offs, 0), (offs, radi))

    # j1 = Joint(c1, c2)
    # j1 = Joint(c1, c2, fillet_factor=0.5, num_subdiv=1)
    # j1 = Joint(c1, c2, num_subdiv=50)
    # j2 = Joint(c2, c3)
    # j2 = Joint(c2, c3, fillet_factor=0.5, num_subdiv=1)
    # j2 = Joint(c2, c3, num_subdiv=50)

    chain = CurveChain([c1, c2, c3])
    chain.width = DEFAULT_LINE_WIDTH * 10
    # chain.color = (1.0, 0.0, 0.0, 1.0)
    if color is not None:
        chain.set_palette_color("byrne_euclid", color)
        chain.set_material_properties(
            roughness=0.95,
            metallic=0.0,
            specular_ior_level=0.05,
            ior=1.5,
            coat_weight=0.0,
            sheen_weight=0.0,
            emission_strength=0.0,
        )
    # chain.bias = -1

    # b = 1
    # j1.bias = b
    # c1.bias = b
    # c2.bias = b
    # c3.bias = b
    # j2.bias = b

    p = Point()
    # chain.bias = 1
    Group([chain, p], name=f"{root.name}_overlays", parent=root).inherit_textures_from(
        get_background(), albedo_mode="modulate", mottling_strength=0.5, ao_strength=1
    )

    pf = profiler
    sched = Scheduler()

    def update(u):
        t1 = u

        # b = -1 + 2 * t
        # j1.bias = b
        # c1.bias = b
        # c2.bias = b
        # c3.bias = b
        # j2.bias = b

        # w = THIN + 0.02 * t
        # j1.width = w
        # c1.width = w
        # c2.width = w
        # c3.width = w
        # j2.width = w

        # pt0 = c3.spline_point(0).co
        # pt1 = pt0.copy()
        # theta = t * 2 * math.pi
        # fact = 2
        # pt1.x = pt0.x - radi * math.cos(fact * theta)
        # pt1.y = pt0.y + radi * math.sin(fact * theta)
        # c3.spline_point(1).co = pt1
        # j2._update_geometry()

        # j1.param_1 = 0.5
        # j2.param_1 = 0.5
        # j1.param_1 = t
        # j2.param_1 = t

        # w = THIN + 0.2 * t1
        # chain.width = w
        # chain.width = DEFAULT_LINE_WIDTH * 30
        # chain.bias = 2 * t1 - 1

        t0 = max(0.0, t1 - 0.45)
        chain.param_0 = t0
        chain.param_1 = t1
        p.location = chain.point(t1)

    sched.add_callback(update, duration=duration, name="CurveJointsProgress", with_previous=True)


def test_curve_loop(duration: timedelta, color: str | None = None) -> None:
    root = Group(name="CurveLoop")
    curves = [
        Segment((-1, -1), (1, -1)),
        Segment((1, -1), (1, 1)),
        Segment((1, 1), (-1, 1)),
        Segment((-1, 1), (-1, -1)),
    ]
    loop = CurveLoop(curves, width=NORMAL_LINE_WIDTH, create_joints=True)
    point = Point(radius=NORMAL_LINE_WIDTH * 1.2)
    if color is not None:
        loop.set_palette_color("byrne_euclid", color)
        point.set_palette_color("byrne_euclid", "yellow1")
    Group([loop, point], name=f"{root.name}_overlays", parent=root).inherit_textures_from(
        get_background(), albedo_mode="modulate", mottling_strength=0.5, ao_strength=1
    ).translate(y=3.5)

    sched = Scheduler()

    def update(u: float) -> None:
        start = u * 2.0
        loop.param_0 = start
        loop.param_1 = start + 0.3
        point.location = loop.point(start + 0.3)

    sched.add_callback(update, duration=duration, name="CurveLoopProgress", with_previous=True)


def test_dashed_curves(duration: timedelta, color: str | None = None) -> None:
    root = Group(name="DashedCurves")
    width = 1.6 * DEFAULT_LINE_WIDTH

    # c1 = Segment((0, -1), (0, 0))
    # c2 = Segment((0, 0), (0.5, 0))
    # c3 = Segment((0.5, 0), (0.5, 1))
    # curve1 = CurveChain([c1, c2, c3], width=width)

    curve2 = BezierSpline([(0, -1), (0, 0), (0.5, 0), (0.5, 1)])
    # curve2.translate(-1, 0)

    # dashed1 = DashedCurve(curve1, width=width)
    # dashed2 = DashedCurve(curve2, width=width)
    dashed2 = curve2.make_dashed()
    dashed2.width = width
    root.add(dashed2)
    if color is not None:
        dashed2.set_palette_color("byrne_euclid", color)
        dashed2.set_material_properties(
            roughness=0.95,
            metallic=0.0,
            specular_ior_level=0.05,
            ior=1.5,
            coat_weight=0.0,
            sheen_weight=0.0,
            emission_strength=0.0,
        )

    dashed2.inherit_textures_from(get_background(), albedo_mode="modulate", mottling_strength=0.5, ao_strength=1)

    gap2 = dashed2._gap_len / dashed2._length
    dash2 = dashed2._dash_len / dashed2._length
    gap_offs = gap2 / (dash2 + gap2)
    scal2 = 1 / (dash2 + gap2)

    sched = Scheduler()

    def updater(u):
        t1 = u
        t0 = max(0, t1 - 0.57)

        # dashed1.offset = t1
        # dashed1.param_0 = t0
        # dashed1.param_1 = t1

        dashed2.offset = gap_offs + scal2 * t1
        dashed2.param_0 = t0
        dashed2.param_1 = t1

    sched.add_callback(updater, duration=duration, name="DashedCurveProgress", with_previous=True)
