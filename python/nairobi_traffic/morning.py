"""Who travels where on a weekday morning: car drivers, matatus and their passengers."""
from dataclasses import dataclass
from math import ceil

import numpy as np

from ._engine import Riders
from .places import CENTRE, ESTATE_KM, ESTATES, TOWN_KM, km_between
from .roads import matatu_lines

HOUR = 3600
COMMUTERS = 0.6        # share of cars that drive from an estate to town; the rest go anywhere
SEATS = 33             # per matatu
SPARE = 1.2            # matatus sent out for every one needed, because they never fill perfectly
SERVICE = 90 * 60      # matatus leave during this time: the hour plus time for people to walk
WALK = 5 / 3.6 / 1.3   # 5 km/h in metres per second, on paths 1.3x longer than a straight line
SAME_STAGE_KM = 0.15   # stops this close together are one stage


@dataclass
class Vehicles:
    """Cars first, then matatus."""
    start: list
    end: list
    via: list      # stages on the way; empty for cars
    depart: list   # second of the day
    smart: list    # reroutes around jams?
    cars: int      # how many of them are cars
    line: list     # which matatu line each matatu runs on, e.g. "35/60"


@dataclass
class People:
    """Everyone who travels by matatu."""
    home: np.ndarray    # junction
    leave: np.ndarray   # second they walk out of the door


def pick_homes(roads, rng, how_many, share):
    """Random junctions in the estates. `share` maps each estate to how many people it sends."""
    weight = np.zeros(roads.nodes)
    for name, estate in ESTATES.items():
        place = roads.near(estate.lon, estate.lat, ESTATE_KM)
        weight[place] += share(estate) / len(place)
    return rng.choice(roads.nodes, how_many, p=weight / weight.sum())


def drivers(roads, cars, seed, smart):
    """Car trips. `smart` is the % of drivers who avoid jams."""
    rng = np.random.default_rng(seed)
    start = rng.integers(0, roads.nodes, cars)
    end = rng.integers(0, roads.nodes, cars)
    commuter = rng.random(cars) < COMMUTERS
    start[commuter] = pick_homes(roads, rng, commuter.sum(), lambda estate: estate.cars)
    end[commuter] = rng.choice(roads.near(*CENTRE, TOWN_KM), commuter.sum())
    depart = rng.integers(0, HOUR, cars)
    avoids_jams = rng.random(cars) * 100 < smart
    return Vehicles(start.tolist(), end.tolist(), [[] for _ in range(cars)], depart.tolist(),
                    avoids_jams.tolist(), cars, [])


def passengers(roads, how_many, seed):
    """People without a car who go to town by matatu, spread over the estates."""
    rng = np.random.default_rng([seed, 1])   # its own dice, so the cars stay the same
    home = pick_homes(roads, rng, how_many, lambda estate: estate.people_without_car)
    return People(home, rng.integers(0, HOUR, how_many))


def group_stages(roads, stages):
    """Stops close together count as one stage: gives, for each junction, the one that stands for all."""
    platform = np.arange(roads.nodes)
    x, y = roads.x[stages], roads.y[stages]
    for i, stage in enumerate(stages):
        same = np.flatnonzero(km_between(x[:i], y[:i], x[i], y[i]) < SAME_STAGE_KM)
        if len(same):
            platform[stage] = platform[stages[same[0]]]
    return platform


def nearest_stage(roads, homes, stages):
    """The closest stage to each home, and the seconds it takes to walk there."""
    away = km_between(roads.x[homes][:, None], roads.y[homes][:, None], roads.x[stages], roads.y[stages])
    nearest = away.argmin(axis=1)
    return stages[nearest], away[np.arange(len(homes)), nearest] * 1000 / WALK


def add_matatus(roads, vehicles, people):
    """Send out matatus where people wait: every stage shares its passengers between the lines
    that stop there, and each line gets enough matatus for its share."""
    if len(people.home) == 0:
        return
    lines = matatu_lines(roads)
    stages = np.unique(np.concatenate([line["stages"][:-1] for line in lines]))
    platform = group_stages(roads, stages)
    waiting = np.bincount(platform[nearest_stage(roads, people.home, stages)[0]], minlength=roads.nodes)
    stops_at = [np.unique(platform[line["stages"][:-1]]) for line in lines]
    lines_here = np.bincount(np.concatenate(stops_at), minlength=roads.nodes)
    for i, (line, stops) in enumerate(zip(lines, stops_at)):
        count = ceil((waiting[stops] / lines_here[stops]).sum() * SPARE / SEATS)
        gap = SERVICE // count
        for k in range(count):
            vehicles.start.append(line["stages"][0])
            vehicles.via.append(line["stages"][1:-1])
            vehicles.end.append(line["stages"][-1])
            vehicles.depart.append(i * 20 % gap + (k + 1) * gap)   # lines do not all start at once
            vehicles.smart.append(True)   # around jams, but never past a stage
            vehicles.line.append(line["line"])


def go_to_stages(roads, people, served):
    """Everyone walks to the nearest stage where matatus stop today.

    `served` is what City.stages_served gave. Returns the Riders for Rust, and when each
    person reaches their stage.
    """
    stages = np.unique(np.concatenate([np.array(s, int) for s in served if s]))
    stage, walk = nearest_stage(roads, people.home, stages)
    arrive = (people.leave + walk).astype(int)
    platform = group_stages(roads, stages)
    return Riders(stage.tolist(), arrive.tolist(), platform.tolist(), SEATS), arrive
