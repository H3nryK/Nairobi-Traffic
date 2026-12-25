"""Lights and roundabouts on a map: which roads go together, and who gives way."""
from dataclasses import replace

import numpy as np
import pytest

from nairobi_traffic.junctions import GREEN, LIGHTS, OFF, POLICE, WORKS, take_turns, whole_junction


def turns(town, light):
    return [({town.name[e] for e in arms}, seconds) for arms, seconds in take_turns(town, light, whole_junction(town, light))]


def test_opposite_sides_go_together(town):
    works, police, _ = town.lights
    for light, street in ((works, "Street 6"), (police, "Street 8")):
        (a, first), (b, second) = turns(town, light)
        assert {frozenset(a), frozenset(b)} == {frozenset({street}), frozenset({"Avenue 12"})}
        assert first == second == GREEN[light.state] / 2


def test_wider_roads_get_a_longer_turn(town):
    wide = town.with_lanes(town.called("Avenue 12"), 1)
    (a, first), (_, second) = turns(wide, town.lights[0])
    assert a == {"Avenue 12"}
    assert first > 1.8 * second


def test_a_light_in_the_middle_of_nowhere_is_refused(town):
    with pytest.raises(ValueError, match="Light 6"):
        whole_junction(town, replace(town.lights[0], lat=0.0))


def test_every_light_costs_time_and_police_cost_more(town):
    # Cars that leave long after each other, so they only wait for lights and never for other cars
    ends = np.random.default_rng(1).integers(0, town.nodes, (2, 100)).tolist()
    trips = town.city.plan(*ends)
    leave = list(range(0, 5000, 50))
    times = {}
    for state in (WORKS, POLICE, OFF):
        lights = [replace(town.lights[0], state=state, lat=float(town.y[n]), lon=float(town.x[n])) for n in range(100, 500, 5)]
        times[state] = np.mean(town.city.drive(trips, leave, 20_000, junctions=town._with(lights=lights).junctions).trip_times)
    assert times[OFF] < times[WORKS] < times[POLICE]
    assert times[OFF] == np.mean(town.city.drive(trips, leave, 20_000).trip_times)


def test_a_new_road_onto_a_roundabout_gives_way_too(town):
    # The block around the first four junctions becomes a roundabout, driven one way round
    a, b, d, c = 0, 1, 35, 36
    around = {(a, b), (b, c), (c, d), (d, a)}
    ring = np.array([pair in around for pair in zip(town.u.tolist(), town.v.tolist())])
    round_town = town._with(roundabout=ring, lights=[]).with_road(c, 600, 1)
    assert not round_town.roundabout[-2:].any()
    trips = round_town.city.plan([600], [d])
    assert len(round_town.junctions.first[-1]) == 1   # the new road that comes in from 600
    assert round_town.city.drive(trips, [0], 9999, junctions=round_town.junctions).trip_times[0] > 0


def test_only_lights_that_work_watch_the_traffic(town):
    assert town.junctions.adjusts == [True, False]   # the third one is off
    assert town.with_lights_fixed().junctions.adjusts == [True] * 3


def test_the_real_list():
    assert len({light.name for light in LIGHTS}) == len(LIGHTS)
    assert {light.state for light in LIGHTS} == {WORKS, POLICE, OFF}
    assert all(-1.45 < light.lat < -1.15 and 36.65 < light.lon < 37.1 and light.why for light in LIGHTS)
