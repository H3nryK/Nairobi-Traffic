"""What can change in the city: a road closes, gets wider or is built, or the broken lights are fixed."""
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .junctions import WORKS, whole_junction
from .roads import RoadMap


@dataclass
class Change:
    title: str
    roads: RoadMap       # the map after the change
    where: np.ndarray    # True for the roads on that map that it is about; for lights, the roads that lead to them
    replan: Callable     # gives everyone's routes after the change, from the routes before it


def make_change(roads, question):
    """Raises ValueError if the question makes no sense on this map."""
    if question.what == "build":
        return build(roads, question.start, question.end, question.lanes)
    if question.what == "lights":
        return fix_lights(roads)
    where = roads.called(question.road)
    if question.what == "close":
        return Change(f"{question.road} closed", roads, where,
                      lambda trips: roads.city.replan(trips, where.tolist()))
    if question.what == "widen":
        # Nobody plans another route for it, but drivers who avoid jams will notice the space
        title = f"{question.road} with {question.lanes} more lane{'s' if question.lanes > 1 else ''}"
        return Change(title, roads.with_lanes(where, question.lanes), where, lambda trips: trips)
    raise ValueError(f"Cannot {question.what!r} a road: only close, widen or build it, or fix the lights")


def fix_lights(roads):
    broken = [light for light in roads.lights if light.state != WORKS]
    if not broken:
        raise ValueError("All the traffic lights on the list work already")
    where = np.zeros(len(roads.u), bool)
    for light in broken:
        inside = whole_junction(roads, light)
        where |= inside[roads.v] & ~inside[roads.u]
    # Nobody plans another route for it, but drivers who avoid jams will notice
    title = f"{len(broken)} broken light{'s' if len(broken) > 1 else ''} fixed"
    return Change(title, roads.with_lights_fixed(), where, lambda trips: trips)


def build(roads, start, end, lanes):
    if not start or not end:
        raise ValueError("A new road needs a start and an end")
    a, b = roads.nearest_junction(*start), roads.nearest_junction(*end)
    if a == b:
        raise ValueError("The new road starts and ends at the same junction")
    wider = roads.with_road(a, b, lanes)
    title = f"New {wider.length[-1] / 1000:.1f} km road, {roads.describe(a)} to {roads.describe(b)}"
    return Change(title, wider, np.arange(len(wider.u)) >= len(roads.u), lambda trips: wider.city.improve(trips))
