"""Turns Rust's film of a day into dots on a map."""
from dataclasses import dataclass

import numpy as np

EVERY = 30   # seconds between two pictures
FLOWING, SLOW, JAMMED, MATATU = range(4)


@dataclass
class Film:
    """Picture after picture. Inside a picture the flowing cars come first, then the slow ones,
    the jammed ones and the matatus, so `counts` is enough to know which dot is what."""
    counts: np.ndarray   # one row per picture: [flowing, slow, jammed, matatus]
    dots: np.ndarray     # longitude, latitude of every dot


def develop(roads, day, cars):
    """`day` is what City.drive gave; vehicles numbered from `cars` up are matatus."""
    kinds = (np.uint32, np.uint32, np.float32, np.float32, np.uint32)
    sizes, road, along, pace, vehicle = (np.frombuffer(b, k) for b, k in zip(day.film_bytes(), kinds))
    # Pace is the share of full speed: 60% or more is flowing, under 30% is jammed
    kind = np.where(pace >= 0.6, FLOWING, np.where(pace >= 0.3, SLOW, JAMMED))
    kind[vehicle >= cars] = MATATU
    picture = np.repeat(np.arange(len(sizes)), sizes)
    order = np.lexsort((kind, picture))
    counts = np.bincount(picture * 4 + kind, minlength=len(sizes) * 4).reshape(-1, 4)
    return Film(counts, roads.point_on(road[order], along[order]).astype(np.float32))
