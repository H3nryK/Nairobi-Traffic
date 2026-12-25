"""The road map: loading it, searching it, and handing it to Rust."""
import ast
import json
from collections import defaultdict
from dataclasses import replace
from functools import cached_property

import numpy as np

from . import junctions
from ._engine import City
from .places import DATA, km_between

NEW_ROAD_SPEED = 60 / 3.6   # like Kangundo Road, in metres per second


class RoadMap:
    """Every road is one-way, from junction u to junction v; two-way streets are stored twice."""

    def __init__(self, file=DATA / "nairobi.npz", lights=junctions.LIGHTS):
        if not file.exists():
            raise SystemExit("No road map yet. Run: nairobi get-map")
        with np.load(file) as saved:
            data = dict(saved)
        self.nodes = int(data["nodes"])
        self.x, self.y = data["x"], data["y"]   # longitude, latitude of each junction
        self.u, self.v = data["u"], data["v"]
        self.length, self.speed = data["length"], data["speed"]   # metres, metres per second
        self.lanes, self.name = data["lanes"], data["name"]
        if "roundabout" not in data:
            raise SystemExit("The road map is an old one, without the roundabouts. Run: nairobi get-map")
        self.roundabout = data["roundabout"]    # True for the pieces of a roundabout
        self.lights = lights
        # The points each road bends through: road i has points shape_at[i] to shape_at[i + 1]
        self.shape, self.shape_at = data["shape"], data["shape_at"]
        self.folder = file.parent
        self._saved = dict(vars(self))   # everything above, without what is worked out later

    def _with(self, **new):
        """A copy of this map with some of its lists replaced."""
        copy = object.__new__(RoadMap)
        vars(copy).update(self._saved | new)
        copy._saved = self._saved | new
        return copy

    def with_lanes(self, chosen, extra):
        """This map with `extra` more lanes on the chosen roads, in each direction."""
        return self._with(lanes=self.lanes + extra * chosen)

    def with_lights_fixed(self):
        """This map with every traffic light working."""
        return self._with(lights=[replace(light, state=junctions.WORKS) for light in self.lights])

    def with_road(self, a, b, lanes):
        """This map with a new straight main road between junctions `a` and `b`, in both directions.
        It passes over or under everything on its way. The two new roads come last in the lists."""
        ends = np.array([[self.x[a], self.y[a]], [self.x[b], self.y[b]]])
        return self._with(
            u=np.append(self.u, [a, b]), v=np.append(self.v, [b, a]),
            length=np.append(self.length, [1000 * km_between(*ends[0], *ends[1])] * 2),
            speed=np.append(self.speed, [NEW_ROAD_SPEED] * 2),
            lanes=np.append(self.lanes, [lanes] * 2),
            name=np.append(self.name, ["New road"] * 2), roundabout=np.append(self.roundabout, [False] * 2),
            shape=np.concatenate([self.shape, ends, ends[::-1]]),
            shape_at=np.append(self.shape_at, self.shape_at[-1] + np.array([2, 4])))

    @cached_property
    def city(self):
        """The same map inside Rust. Built once, the first time it is needed."""
        return City(self.nodes, self.u.tolist(), self.v.tolist(), self.length.tolist(),
                    self.speed.tolist(), self.lanes.astype(float).tolist())

    @cached_property
    def junctions(self):
        """The rules of the traffic lights and roundabouts, inside Rust."""
        return junctions.rules(self)

    def near(self, lon, lat, radius):
        """Junctions within `radius` km of a place."""
        return np.flatnonzero(km_between(self.x, self.y, lon, lat) < radius)

    @cached_property
    def _names(self):
        """The different names on the map, and which of them each road has."""
        names, which = np.unique(self.name, return_inverse=True)
        return [split_name(name) for name in names.tolist()], which

    @cached_property
    def road_names(self):
        """All road names, biggest road first, so search boxes can suggest the ones that matter.
        Stretches with several names count for each."""
        names, which = self._names
        size = defaultdict(float)
        for some, metres in zip(names, np.bincount(which, self.length * self.lanes)):
            for name in some:
                size[name] += metres
        return sorted(size, key=lambda name: (-size[name], name))

    def called(self, road):
        """True for every stretch with this name. If no road is called exactly that,
        part of a name will do: "Uhuru" finds Uhuru Highway."""
        names, which = self._names
        found = np.array([road in some for some in names])
        if not found.any() and road:
            found = np.array([any(road.lower() in name.lower() for name in some) for some in names])
        if not found.any():
            raise ValueError(f"No road called {road!r} on the map")
        return found[which]

    @cached_property
    def _metres(self):
        """Distance to every shape point, counted on from one road to the next."""
        step = 1000 * km_between(*self.shape[1:].T, *self.shape[:-1].T)
        step[self.shape_at[1:-1] - 1] = 0   # the jump to the next road is not a drive
        return np.concatenate([[0], np.cumsum(step)])

    def point_on(self, road, along):
        """Longitude and latitude of points on roads. `along` goes from 0 (start) to 1 (end)."""
        first, last = self.shape_at[road], self.shape_at[np.add(road, 1)] - 1
        metres = self._metres
        target = metres[first] + (metres[last] - metres[first]) * along
        before = np.clip(np.searchsorted(metres, target, side="right") - 1, first, last - 1)
        gap = metres[before + 1] - metres[before]
        share = np.where(gap > 0, (target - metres[before]) / np.where(gap > 0, gap, 1), 0)
        return self.shape[before] + (self.shape[before + 1] - self.shape[before]) * share[:, None]

    def name_at(self, lon, lat, within=60):
        """The name of the road at a spot, or None if there is none within some metres. Big roads
        go first: they are the ones you see, and click on, when the map is zoomed out."""
        a, b = self.shape[:-1], self.shape[1:]
        close = np.flatnonzero(km_between(*a.T, lon, lat) < 1)   # 1 km: longer than any straight piece
        road = np.searchsorted(self.shape_at, close, side="right") - 1
        inside = close + 1 < self.shape_at[road + 1]             # not the jump to the next road
        close, road = close[inside], road[inside]
        scale = np.array([111_300, 110_600])
        start, piece = (a[close] - [lon, lat]) * scale, (b[close] - a[close]) * scale
        share = np.clip(-(start * piece).sum(1) / np.maximum((piece ** 2).sum(1), 1e-9), 0, 1)
        away = np.hypot(*(start + piece * share[:, None]).T)
        near = away <= within
        away, road = away[near], road[near]
        names, which = self._names
        for i in np.lexsort((away, ~self._big[road])):
            if names[which[road[i]]]:
                return names[which[road[i]]][0]
        return None

    @cached_property
    def _big(self):
        """Main roads: more than one lane, or 50 km/h and up."""
        return (self.lanes > 1) | (self.speed * 3.6 > 49.5)

    def nearest_junction(self, lon, lat):
        return int(km_between(self.x, self.y, lon, lat).argmin())

    def junction_at(self, lon, lat, within=500):
        """The junction someone means when they point at a spot: the closest one on a main road,
        or else the closest one. None if there is none within some metres."""
        away = 1000 * km_between(self.x, self.y, lon, lat)
        main = np.zeros(self.nodes, bool)
        main[self.u[self._big]] = main[self.v[self._big]] = True
        best = np.lexsort((away, ~(main & (away <= within))))[0]
        return int(best) if away[best] <= within else None

    def describe(self, junction):
        """A name for a junction: the road it is on, or a known road close by."""
        spot = self.x[junction], self.y[junction]
        near = self.name_at(*spot, 900)
        return self.name_at(*spot, 30) or (f"near {near}" if near else "a side street")

    def lines(self, chosen):
        """The shapes of the chosen roads, each a list of [longitude, latitude]."""
        return [self.shape[self.shape_at[i]:self.shape_at[i + 1]].round(6).tolist() for i in np.flatnonzero(chosen)]


def split_name(name):
    """OSM gives 'Juja Road', 'nan' (no name) or "['Juja Road', 'Ring Road']" (several)."""
    if name == "nan":
        return []
    return ast.literal_eval(name) if name.startswith("[") else [name]


def matatu_lines(roads):
    """The matatu lines, with their stages as junctions on this map."""
    file = roads.folder / "matatus.json"
    if not file.exists():
        raise SystemExit("No matatu lines yet. Run: nairobi get-matatus")
    data = json.loads(file.read_text())
    if data["nodes"] != roads.nodes:
        raise SystemExit("The map has changed since the matatus were placed. Run: nairobi get-matatus")
    return data["lines"]
