"""The vehicle in the logo: the Cadillac Escalade (2021-) in side profile, front to the right, as a line drawing.

Drawn to the factory dimensions — overall length 211.9 in, wheelbase 120.9 in, height 76.7 in, 275/50R22
tyres (32.8 in) — with the positions of the glass, pillars, doors, lamps and arches measured from side-on
photographs of the model and checked against the owner's own photos of the car. No badge, no plate.

Coordinates are inches: x from the rear bumper, y up from the ground. A point written (x, y, "c") is a sharp
corner; every other point is smoothed through with a Catmull-Rom spline. `paths()` maps them into the
logo's art box (ART_W x ART_H). Each stroke's role becomes its animation class (static/site.css).
"""
from __future__ import annotations

import math
from functools import lru_cache

ART_W, ART_H = 420.0, 136.0          # the art box (viewBox 0 0 ART_W ART_H)
_X0, _GROUND, _K = 30.0, 128.0, 1.62  # inches -> art units: X = _X0 + x*_K, Y = _GROUND - y*_K

LENGTH, WHEELBASE, HEIGHT, TYRE_D, RIM_D = 211.9, 120.9, 76.7, 32.8, 22.0
REAR_AXLE = 51.8                      # from the rear bumper; front overhang 39.2 in
AXLES = (REAR_AXLE, REAR_AXLE + WHEELBASE)

# name: (points, closed, role)
STROKES: dict[str, tuple[list, bool, str]] = {
    # outline: rear bumper and tailgate, roof spoiler, roof, windscreen, bonnet, nose, front and rear wheel
    # arches, running board
    "body": ([(33.4, 12.2, "c"), (12.0, 13.5), (4.3, 15.4), (0.5, 17.5), (-0.2, 21.3), (0.2, 24.0), (1.4, 28.4),
              (4.3, 31.9), (5.9, 35.6), (7.5, 38.5), (7.8, 43.1), (8.0, 50.2), (9.0, 55.9), (10.5, 60.3),
              (12.3, 64.6), (14.4, 69.0, "c"), (10.7, 72.0), (16.5, 74.3), (31.4, 76.3), (71.9, 76.7),
              (108.0, 76.3), (112.8, 75.1, "c"), (123.6, 71.5), (135.6, 65.2), (146.5, 58.8), (153.0, 55.3, "c"),
              (171.5, 53.0), (194.2, 51.2), (204.1, 49.0), (208.1, 46.7), (210.2, 44.1), (211.6, 40.1),
              (211.8, 33.5), (211.6, 26.9), (210.8, 21.8), (209.7, 16.7), (207.6, 13.9), (199.6, 12.9),
              (192.6, 12.7, "c"), (192.6, 20.8), (190.5, 28.4), (186.8, 35.5), (179.3, 38.3), (171.5, 38.8),
              (164.3, 37.5), (158.5, 34.0), (155.8, 28.4), (155.1, 20.8), (155.1, 11.2, "c"), (68.5, 10.6, "c"),
              (68.3, 23.3), (62.3, 33.0), (51.7, 36.0), (39.4, 33.5), (32.8, 25.9), (31.4, 16.7)], True, "body"),
    # the side glass: quarter window, rear and front door windows, as one band
    "glass": ([(13.9, 54.3, "c"), (17.6, 63.4), (21.3, 71.0), (25.6, 72.5), (67.1, 72.8), (105.6, 72.8),
               (109.4, 72.3), (121.0, 67.4), (133.0, 60.9), (137.3, 57.3, "c"), (136.8, 54.3, "c")], True, "window"),
    "pillar_c": ([(58.9, 54.3), (68.1, 72.5)], False, "fade"),
    "pillar_c2": ([(64.7, 54.3), (73.8, 72.5)], False, "fade"),
    "pillar_b": ([(103.7, 54.3), (104.1, 72.5)], False, "fade"),
    "pillar_b2": ([(106.5, 54.3), (107.0, 72.5)], False, "fade"),
    "mirror": ([(137.8, 58.8), (144.5, 58.3), (146.9, 55.8), (146.5, 51.7), (143.6, 50.2), (138.8, 50.7),
                (136.8, 53.8)], True, "fade"),
    "shoulder": ([(11.2, 50.7), (151.8, 49.7), (190.0, 46.7)], False, "fade"),      # the crease, lamp to lamp
    "lower_crease": ([(70.9, 24.8), (154.2, 26.9)], False, "fade"),
    "running_board": ([(70.9, 13.7), (153.7, 14.2)], False, "fade"),
    "door_front": ([(151.8, 53.8), (152.2, 34.0)], False, "fade"),
    "door_b": ([(104.6, 54.3), (105.1, 11.2)], False, "fade"),
    "door_rear": ([(60.8, 54.3), (60.8, 37.0), (63.2, 32.5)], False, "fade"),
    "handle_front": ([(107.0, 47.2), (116.6, 47.2)], False, "fade"),
    "handle_rear": ([(65.7, 47.2), (75.3, 47.2)], False, "fade"),
    "tail_lamp": ([(13.3, 63.4), (11.2, 55.3), (10.1, 45.1), (9.1, 36.0)], False, "fade"),   # the tall vertical lamp
    "rear_bumper": ([(3.2, 28.9), (32.0, 27.9)], False, "fade"),
    "headlamp": ([(190.0, 46.7, "c"), (208.1, 46.1), (210.2, 44.1), (210.8, 41.1, "c"), (192.1, 42.6, "c")],
                 True, "fade"),
    "led_blade": ([(201.2, 38.0, "c"), (203.8, 38.0, "c"), (206.5, 16.2, "c"), (203.8, 16.2, "c")], True, "fade"),
}
# light running along the roof, windscreen and bonnet (only while the logo animates)
GLINT = [(16.5, 74.3), (31.4, 76.3), (71.9, 76.7), (108.0, 76.3), (112.8, 75.1), (123.6, 71.5), (135.6, 65.2),
         (146.5, 58.8), (153.0, 55.3), (171.5, 53.0), (194.2, 51.2), (204.1, 49.0)]
STAR = (210.2, 43.6)                  # the headlamp


def to_art(x: float, y: float) -> tuple[float, float]:
    return _X0 + x * _K, _GROUND - y * _K


def _f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def spline(points: list, closed: bool) -> str:
    """Catmull-Rom through the points as cubic Beziers; corner points ("c") get no tangent."""
    pts = [(*to_art(p[0], p[1]), len(p) > 2) for p in points]
    n = len(pts)
    at = (lambda i: pts[i % n]) if closed else (lambda i: pts[max(0, min(n - 1, i))])
    d = [f"M{_f(pts[0][0])} {_f(pts[0][1])}"]
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        if p1[2] and p2[2]:
            d.append(f"L{_f(p2[0])} {_f(p2[1])}")
            continue
        c1 = p1[:2] if p1[2] else (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = p2[:2] if p2[2] else (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d.append(f"C{_f(c1[0])} {_f(c1[1])} {_f(c2[0])} {_f(c2[1])} {_f(p2[0])} {_f(p2[1])}")
    return "".join(d) + ("Z" if closed else "")


def _circle(cx: float, cy: float, r: float) -> str:
    """A circle as a path (so pathLength normalises its draw-on animation), starting at the top."""
    return (f"M{_f(cx)} {_f(cy - r)}A{_f(r)} {_f(r)} 0 1 1 {_f(cx)} {_f(cy + r)}"
            f"A{_f(r)} {_f(r)} 0 1 1 {_f(cx)} {_f(cy - r)}Z")


def _spokes(cx: float, cy: float, r0: float, r1: float, n: int = 10) -> str:
    d = []
    for k in range(n):
        a = math.radians(90 + k * 360 / n)
        d.append(f"M{_f(cx + r0 * math.cos(a))} {_f(cy - r0 * math.sin(a))}"
                 f"L{_f(cx + r1 * math.cos(a))} {_f(cy - r1 * math.sin(a))}")
    return "".join(d)


@lru_cache(maxsize=None)
def paths() -> dict[str, tuple[str, str]]:
    """name -> (role, path data in art coordinates), in drawing order."""
    out = {name: (role, spline(pts, closed)) for name, (pts, closed, role) in STROKES.items()}
    for i, axle in enumerate(AXLES):
        cx, cy = to_art(axle, TYRE_D / 2)
        out[f"tyre{i}"] = ("wheel", _circle(cx, cy, TYRE_D / 2 * _K))
        out[f"rim{i}"] = ("fade", _circle(cx, cy, RIM_D / 2 * _K))
        out[f"spokes{i}"] = ("fade", _spokes(cx, cy, 3.4 * _K, RIM_D / 2 * _K - 0.6))
        out[f"hub{i}"] = ("fade", _circle(cx, cy, 2.6 * _K))
    out["glint"] = ("glint", spline(GLINT, False))
    out["ground"] = ("ground", f"M0 {_f(_GROUND)}H{_f(ART_W)}")
    return out


def star() -> tuple[float, float]:
    return to_art(*STAR)
