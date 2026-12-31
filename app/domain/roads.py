"""Measured road miles between the towns and the places most rides go to or from, the hubs: the airports and Manhattan
(benchmarks/road_miles.json, written by tools/road_miles.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import geo

Point = tuple[float, float]


class Roads:
    """`miles` answers for any point: the nearest town's measured drive, corrected for how much nearer or farther the
    point itself is."""

    def __init__(self, hubs: dict[str, Point], towns: list[list]):
        self.hubs = hubs                                                 # code -> where it is
        self._column = {code: i + 2 for i, code in enumerate(hubs)}
        self._towns = towns                                              # [lat, lon, miles to each hub in turn]
        self._nearest: dict[Point, list] = {}

    @classmethod
    def load(cls, path: Path, points: dict[str, Point]) -> "Roads":
        doc = json.loads(path.read_text(encoding="utf-8"))
        return cls({code: points[code] for code in doc["hubs"]}, doc["towns"])

    def nearest(self, at: Point) -> list:
        """The measured town nearest to a point."""
        if at not in self._nearest:
            self._nearest[at] = min(self._towns, key=lambda t: (t[0] - at[0]) ** 2 + (0.76 * (t[1] - at[1])) ** 2)
        return self._nearest[at]

    def miles(self, at: Point, hub: str, there: Point, factor: float) -> Optional[float]:
        """Road miles between a point and `there`, a place at the hub (the airport itself; anywhere in Manhattan):
        the nearest town's drive to the hub + `factor` x the difference between the two straight lines."""
        town = self.nearest(at)
        measured = town[self._column[hub]]
        if measured is None:
            return None
        straight = geo.haversine_mi(at, there)
        return max(measured + factor * (straight - geo.haversine_mi((town[0], town[1]), self.hubs[hub])), straight)
