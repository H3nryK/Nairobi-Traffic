"""What can change in the city: a road closes, a road gets wider, or a new road is built."""
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .roads import RoadMap


@dataclass
class Change:
    title: str
    roads: RoadMap       # the map after the change
    where: np.ndarray    # True for the roads on that map that it is about
    replan: Callable     # gives everyone's routes after the change, from the routes before it


def make_change(roads, question):
    """Raises ValueError if the question makes no sense on this map."""
    if question.what == "build":
        return build(roads, question.start, question.end, question.lanes)
    where = roads.called(question.road)
    if question.what == "close":
        return Change(f"{question.road} closed", roads, where,
                      lambda trips: roads.city.replan(trips, where.tolist()))
    if question.what == "widen":
        # Nobody plans another route for it, but drivers who avoid jams will notice the space
        title = f"{question.road} with {question.lanes} more lane{'s' if question.lanes > 1 else ''}"
        return Change(title, roads.with_lanes(where, question.lanes), where, lambda trips: trips)
    raise ValueError(f"Cannot {question.what!r} a road: only close, widen or build")


def build(roads, start, end, lanes):
    if not start or not end:
        raise ValueError("A new road needs a start and an end")
    a, b = roads.nearest_junction(*start), roads.nearest_junction(*end)
    if a == b:
        raise ValueError("The new road starts and ends at the same junction")
    wider = roads.with_road(a, b, lanes)
    names = [roads.name_at(roads.x[n], roads.y[n], 300) or "a side street" for n in (a, b)]
    title = f"New {wider.length[-1] / 1000:.1f} km road from {names[0]} to {names[1]}"
    return Change(title, wider, np.arange(len(wider.u)) >= len(roads.u), lambda trips: wider.city.improve(trips))
