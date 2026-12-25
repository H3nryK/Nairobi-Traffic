"""Who has to wait at a junction: traffic lights, police who do the work of a broken light, and roundabouts.

LIGHTS is a list to edit. Nobody publishes which lights in Nairobi work, so it is put together from:

- [map]    OpenStreetMap has a traffic light on this spot.
- [kura]   The roads authority KURA keeps lights running at 20 junctions on the Western Ring Road, Ngong Road
           and the Eastern Missing Links: https://kura.go.ke/news/intelligent-transport-systems/13363/
           It does not name them. The first ones went from Yaya Centre over Kileleshwa to Waiyaki Way:
           https://www.the-star.co.ke/sasa/entertainment/2022-04-17-ai-bringing-order-to-nairobi-traffic-kura
- [upgrade] KURA is putting new lights here, on "existing junctions". They should be ready in February 2027:
           https://kura.go.ke/wp-content/uploads/2024/11/press-release-on-NAIROBI-ITS.pdf
- [county] "All the traffic management lights in the City are not working. We have resorted to traffic marshals
           and traffic police officers." County Assembly, 29 April 2025:
           https://nairobiassembly.go.ke/ncca/wp-content/uploads/hansard/2025/29th-April-2025.pdf
- [guess]  Nobody says so. It fits what the others say, but it can be wrong.
"""
from dataclasses import dataclass

import numpy as np

from ._engine import Junctions
from .places import km_between

WORKS, POLICE, OFF = "works", "police", "off"


@dataclass(frozen=True)
class Light:
    name: str
    lat: float   # latitude first, the way Google Maps copies it
    lon: float
    state: str   # WORKS; POLICE: broken, officers wave the cars through; OFF: broken, everyone just drives
    why: str     # see the top of this file


LIGHTS = [
    Light("Ngong Road / Hospital Road", -1.29616, 36.80855, WORKS, "map, kura"),
    Light("Ngong Road / Ring Road Kilimani", -1.29967, 36.78819, WORKS, "kura, guess"),
    Light("Ring Road Kilimani / Argwings Kodhek Road", -1.29226, 36.78720, WORKS, "map, kura"),
    Light("Cotton Avenue / Lenana Road", -1.28926, 36.78690, WORKS, "kura, guess"),
    Light("Cotton Avenue / Dennis Pritt Road", -1.28548, 36.78803, WORKS, "kura, guess"),
    Light("Cotton Avenue / Oloitoktok Road", -1.28331, 36.78559, WORKS, "kura, guess"),
    Light("Ring Road Kileleshwa / Mandera Road", -1.27568, 36.79506, WORKS, "kura, guess"),
    Light("Ring Road Kileleshwa / Riverside Drive", -1.27168, 36.80147, WORKS, "kura, guess"),
    Light("Ring Road Westlands / Rhapta Road", -1.26590, 36.80062, WORKS, "kura, guess"),
    Light("Juja Road / Dr Griffin Road", -1.27025, 36.83663, WORKS, "map, guess"),

    Light("Haile Selassie Roundabout", -1.29272, 36.82039, POLICE, "map, county"),
    Light("Kenyatta Avenue / Uhuru Highway", -1.28657, 36.81734, POLICE, "map, county"),
    Light("University Way Roundabout", -1.28173, 36.81498, POLICE, "map, county"),
    Light("Kenyatta Avenue / Koinange Street", -1.28550, 36.81948, POLICE, "upgrade, county"),
    Light("Kenyatta Avenue / Moi Avenue", -1.28342, 36.82361, POLICE, "upgrade, county"),
    Light("Nyayo Stadium Roundabout", -1.30493, 36.82651, POLICE, "guess"),
    Light("Globe Roundabout", -1.27860, 36.82119, POLICE, "guess"),

    Light("Langata Road, near Wilson Airport", -1.32309, 36.80177, OFF, "map, county"),
]

# Seconds of green that the roads share before everyone has had a turn. Lights that work watch the traffic
# (KURA's have vehicle detectors), so for them this is the most: a turn ends early when nobody comes through.
# Officers let one side go for minutes. Nobody has measured that, so their number is a guess too.
GREEN = {WORKS: 80, POLICE: 230}
SAME_JUNCTION_KM = 0.04   # points this close to the light belong to its junction...
SAME_RING_KM = 0.1        # ...and so does a roundabout, which can be wide
APPROACH = 60      # metres before the junction where we look which way a road comes in


def rules(roads):
    """What Rust needs to know about the end of every road."""
    n = len(roads.u)
    which, turns, adjusts, first = [None] * n, [], [], [[] for _ in range(n)]
    directed = np.zeros(roads.nodes, bool)   # junctions where a light or an officer decides
    for light in roads.lights:
        if light.state != OFF:
            inside = whole_junction(roads, light)
            directed |= inside
            sides = take_turns(roads, light, inside)
            for turn, (arms, _) in enumerate(sides):
                for e in arms:
                    which[e] = len(turns), turn
            if sides:
                turns.append([seconds for _, seconds in sides])
                adjusts.append(light.state == WORKS)
    # Everywhere else, cars on a roundabout go before the cars that want to get on
    going_round = {}
    for e in np.flatnonzero(roads.roundabout & ~directed[roads.v]):
        going_round.setdefault(int(roads.v[e]), []).append(int(e))
    for e in np.flatnonzero(~roads.roundabout & np.isin(roads.v, list(going_round))):
        first[e] = going_round[int(roads.v[e])]
    return Junctions(which, turns, adjusts, first)


def whole_junction(roads, light):
    """True for the points of the map that make up this junction: those close to the light, and all
    of the roundabout if there is one. A crossing of two wide roads is at least four points."""
    away = km_between(roads.x, roads.y, light.lon, light.lat)
    ring = np.flatnonzero(roads.roundabout)
    inside = away < SAME_JUNCTION_KM
    inside[roads.u[ring]] |= away[roads.u[ring]] < SAME_RING_KM
    if not inside.any():
        raise ValueError(f"There is no junction where the light {light.name!r} should be")
    size = 0
    while size < inside.sum():   # go on until the whole ring is in
        size = inside.sum()
        touched = ring[inside[roads.u[ring]] | inside[roads.v[ring]]]
        inside[roads.u[touched]] = inside[roads.v[touched]] = True
    return inside


def take_turns(roads, light, inside):
    """The roads that go together, and for how many seconds: first the biggest road from both sides,
    then the roads that cross it. The more lanes, the longer the turn."""
    arms = np.flatnonzero(inside[roads.v] & ~inside[roads.u])
    before = roads.point_on(arms, 1 - np.minimum(APPROACH / roads.length[arms], 1))
    end = roads.v[arms]
    way = np.arctan2((roads.y[end] - before[:, 1]) * 110.6, (roads.x[end] - before[:, 0]) * 111.3)
    lanes = roads.lanes[arms]
    biggest = np.lexsort((roads.speed[arms], lanes))[-1]
    in_line = np.abs((way - way[biggest] + np.pi / 2) % np.pi - np.pi / 2) < np.pi / 4
    same_name = roads.name[arms] == roads.name[arms[biggest]]   # a road can bend at a junction
    main = in_line | same_name
    if main.all():
        main = same_name
    if main.all():
        return []   # nothing crosses here
    a, b = int(lanes[main].max()), int(lanes[~main].max())
    green = GREEN[light.state]
    longest = round(green * min(max(a / (a + b), 1 / 3), 2 / 3))
    return [(arms[main], longest), (arms[~main], green - longest)]
