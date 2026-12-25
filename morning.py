"""Who travels where on a weekday morning. Used by run.py and live_map.py."""
import json, sys
from pathlib import Path
import numpy as np

CENTRE = (36.822, -1.286)   # longitude, latitude

# Cars owned in each estate: households x share that own a car (2019 census, KNBS volumes II and IV)
ESTATES = {
    "Umoja": (36.890, -1.284, 43_458 * 0.115),
    "Kayole": (36.911, -1.273, 40_194 * 0.115 + 23_662 * 0.106),   # with Kayole North
    "Kasarani": (36.918, -1.228, 66_607 * 0.119),                  # with Mwiki
    "Kibera": (36.775, -1.306, 39_593 * 0.094),
}

def near(m, lon, lat, radius):
    """Junctions within `radius` km of a place."""
    km = np.hypot((m["x"] - lon) * 111.3, (m["y"] - lat) * 110.6)
    return np.flatnonzero(km < radius)

def car_trips(m, cars, seed, smart):
    """60% of cars drive from an estate to town, the rest go anywhere. `smart` = % who avoid jams."""
    rng = np.random.default_rng(seed)
    nodes = int(m["nodes"])
    town = near(m, *CENTRE, 2)
    weight = np.zeros(nodes)                       # how likely a commuter starts at each junction
    for lon, lat, owned in ESTATES.values():
        place = near(m, lon, lat, 1.5)
        weight[place] += owned / len(place)

    start = rng.integers(0, nodes, cars)
    end = rng.integers(0, nodes, cars)
    commuter = rng.random(cars) < 0.6
    start[commuter] = rng.choice(nodes, commuter.sum(), p=weight / weight.sum())
    end[commuter] = rng.choice(town, commuter.sum())
    depart = rng.integers(0, 3600, cars)           # all leave within 1 hour
    avoid = rng.random(cars) * 100 < smart
    return start.tolist(), end.tolist(), depart.tolist(), avoid.tolist()

def matatu_trips(m, gap):
    """On every line a matatu leaves each `gap` minutes for an hour. 0 = no matatus."""
    if gap <= 0:
        return [], []
    if not Path("matatus.json").exists():
        sys.exit("No matatu lines yet. Run: python get_matatus.py")
    data = json.loads(Path("matatus.json").read_text())
    if data["nodes"] != int(m["nodes"]):
        sys.exit("The map has changed since the matatus were placed. Run: python get_matatus.py")
    stages, depart = [], []
    for i, line in enumerate(data["lines"]):
        for t in range(i * 20 % (gap * 60), 3600, gap * 60):   # lines start 20 seconds apart
            stages.append(line["stages"])
            depart.append(t)
    return stages, depart

def morning(m, cars, seed, smart, gap):
    """Everyone on the road: cars first, then matatus."""
    start, end, depart, avoid = car_trips(m, cars, seed, smart)
    stages, leave = matatu_trips(m, gap)
    return {
        "start": start + [s[0] for s in stages],
        "end": end + [s[-1] for s in stages],
        "via": [[] for _ in start] + [s[1:-1] for s in stages],   # stages on the way
        "depart": depart + leave,
        "avoid": avoid + [False] * len(stages),                   # matatus keep to their line
    }
