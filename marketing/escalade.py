"""The vehicle in the logo: the Cadillac Escalade in side profile, as a line drawing facing right.

Traced from the side view the owner chose (an Escalade ESV, the 2025 design with the vertical headlamp
stack), mirrored so the car faces right: the outline follows the photo's silhouette, and the glass, pillars,
doors, lamps, arches and wheels follow its details. No badge and no plate.

Points are in that picture's pixels (2000 x 667, car facing left, ground at y = 640) so the trace can be
checked or extended against it. A point written (x, y, "c") is a sharp corner; every other point is
smoothed through with a Catmull-Rom spline. `paths()` mirrors and maps them into the logo's art box
(ART_W x ART_H). Each stroke's role becomes its animation class (static/site.css).
"""
from __future__ import annotations

import math
from functools import lru_cache

ART_W, ART_H = 420.0, 132.0          # the art box (viewBox 0 0 ART_W ART_H)
_REAR, _GROUND_PX = 1876.0, 640.0    # the picture's rear-most x and ground line
_X0, _GROUND, _K = 26.0, 126.0, 0.19  # art: X = _X0 + (_REAR - x)*_K, Y = _GROUND - (_GROUND_PX - y)*_K

WHEELS = ((395, 510), (1482, 511))   # centres
TYRE_R, RIM_R = 130.0, 101.0

# name: (points, closed, role)
STROKES: dict[str, tuple[list, bool, str]] = {
    # outline: nose, bonnet, windscreen, roof with rails, spoiler, tailgate and rear bumper, rear wheel arch,
    # running board, front wheel arch
    "body": ([(243, 536, "c"), (215, 536), (149, 522), (130, 503), (128, 470), (122, 438), (119, 413), (126, 380),
              (127, 305), (132, 280), (145, 250), (159, 237), (183, 229), (220, 221), (305, 209), (443, 196),
              (502, 197), (519, 196, "c"), (568, 161), (662, 104), (730, 67, "c"), (765, 54), (800, 42), (880, 34),
              (988, 26), (1327, 27), (1621, 34), (1683, 44), (1750, 50), (1797, 59), (1801, 64, "c"), (1790, 78),
              (1767, 84, "c"), (1790, 115), (1811, 151), (1832, 185), (1841, 206), (1846, 231), (1845, 300),
              (1846, 334), (1850, 350), (1851, 375), (1860, 388), (1874, 396), (1875, 430), (1873, 460), (1868, 480),
              (1852, 493), (1840, 503), (1811, 506), (1759, 511), (1700, 516), (1630, 523, "c"), (1625, 470),
              (1612, 425), (1592, 388), (1558, 358), (1512, 340), (1460, 336), (1410, 343), (1372, 362), (1347, 395),
              (1333, 445), (1326, 500), (1322, 540, "c"), (1297, 543), (564, 548, "c"), (556, 530), (548, 505),
              (544, 470), (538, 441), (520, 392), (494, 361), (457, 343), (420, 337), (381, 337), (334, 343),
              (300, 357), (280, 385), (266, 415), (254, 447), (249, 480), (245, 505)], True, "body"),
    # the side glass as one band, with the beltline's kick-up under the rear quarter window
    "glass": ([(680, 211, "c"), (1437, 211), (1458, 198, "c"), (1788, 198, "c"), (1752, 67, "c"), (1500, 62),
               (1300, 63), (1000, 66), (925, 70), (880, 72), (822, 75), (766, 92), (704, 126), (686, 165)],
              True, "window"),
    "pillar_b": ([(913, 72), (913, 211)], False, "fade"),
    "pillar_b2": ([(994, 66), (994, 211)], False, "fade"),
    "pillar_c": ([(1209, 64), (1209, 211)], False, "fade"),
    "pillar_d": ([(1323, 64), (1396, 211)], False, "fade"),          # the raked D-pillar
    "pillar_d2": ([(1350, 62), (1458, 198)], False, "fade"),
    "mirror": ([(614, 185), (632, 160), (668, 163), (679, 180), (680, 212), (660, 238), (624, 235), (606, 222)],
               True, "fade"),
    "shoulder": ([(262, 262), (560, 247), (1300, 240), (1825, 234)], False, "fade"),   # the crease, lamp to lamp
    "lower_crease": ([(585, 432), (1270, 414)], False, "fade"),
    "running_board": ([(556, 503), (1322, 500)], False, "fade"),
    "door_front": ([(566, 214), (569, 330), (578, 490)], False, "fade"),
    "door_middle": ([(955, 212), (950, 330), (947, 497)], False, "fade"),
    "door_rear": ([(1308, 212), (1294, 330), (1275, 495)], False, "fade"),
    "handle_front": ([(848, 264), (925, 264)], False, "fade"),
    "handle_rear": ([(1185, 264), (1260, 264)], False, "fade"),
    # headlamp: the horizontal blade turning down into the vertical lamp stack
    "headlamp": ([(140, 262), (256, 266), (226, 294), (196, 432)], False, "fade"),
    "headlamp_in": ([(140, 272), (236, 276), (212, 300), (184, 428)], False, "fade"),
    "tail_lamp": ([(1752, 84), (1790, 148), (1814, 198), (1825, 260), (1828, 328), (1845, 336)], False, "fade"),
    "rear_bumper": ([(1708, 465), (1838, 463)], False, "fade"),
}
# light running along the roof, windscreen and bonnet, rear to front (only while the logo animates)
GLINT = [(1797, 59), (1683, 44), (1500, 30), (1327, 27), (988, 26), (880, 34), (800, 42), (730, 67), (662, 104),
         (568, 161), (519, 196), (443, 196), (305, 209), (220, 221), (159, 237)]
STAR = (140, 264)                     # the front of the headlamp


def to_art(x: float, y: float) -> tuple[float, float]:
    return _X0 + (_REAR - x) * _K, _GROUND - (_GROUND_PX - y) * _K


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
    """Split spokes: each spoke a narrow V from the hub to the rim."""
    d = []
    for k in range(n):
        a = math.radians(90 + k * 360 / n)
        for off in (-0.09, 0.09):
            d.append(f"M{_f(cx + r0 * math.cos(a))} {_f(cy - r0 * math.sin(a))}"
                     f"L{_f(cx + r1 * math.cos(a + off))} {_f(cy - r1 * math.sin(a + off))}")
    return "".join(d)


@lru_cache(maxsize=None)
def paths() -> dict[str, tuple[str, str]]:
    """name -> (role, path data in art coordinates), in drawing order."""
    out = {name: (role, spline(pts, closed)) for name, (pts, closed, role) in STROKES.items()}
    for i, (x, y) in enumerate(WHEELS):
        cx, cy = to_art(x, y)
        out[f"tyre{i}"] = ("wheel", _circle(cx, cy, TYRE_R * _K))
        out[f"rim{i}"] = ("fade", _circle(cx, cy, RIM_R * _K))
        out[f"spokes{i}"] = ("fade", _spokes(cx, cy, 0.2 * RIM_R * _K, RIM_R * _K - 0.6))
        out[f"hub{i}"] = ("fade", _circle(cx, cy, 0.15 * RIM_R * _K))
    out["glint"] = ("glint", spline(GLINT, False))
    out["ground"] = ("ground", f"M0 {_f(_GROUND)}H{_f(ART_W)}")
    return out


def star() -> tuple[float, float]:
    return to_art(*STAR)
