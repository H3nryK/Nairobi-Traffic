"""The Rust engine on tiny cities where the right answer can be worked out by hand."""
import numpy as np
import pytest

from nairobi_traffic import City, Junctions, Riders


def roads(*rows):
    """City from rows of (from, to, metres, metres per second), one lane each."""
    u, v, length, speed = zip(*rows)
    return City(max(u + v) + 1, list(u), list(v), [float(x) for x in length], [float(x) for x in speed], [1.0] * len(u))


def film(day):
    kinds = (np.uint32, np.uint32, np.float32, np.float32, np.uint32)
    return [np.frombuffer(b, k) for b, k in zip(day.film_bytes(), kinds)]


# 0 -> 1 -> 2 -> 3, ten seconds each, and a slow way round 1 -> 2 through 4
LINE = roads((0, 1, 100, 10), (1, 2, 100, 10), (2, 3, 100, 10), (1, 4, 200, 10), (4, 2, 200, 10), (3, 0, 500, 10))


def test_lonely_car_drives_at_full_speed():
    assert LINE.drive(LINE.plan([0], [3]), [0], 999).trip_times == [30]


def test_closed_road_means_a_detour_only_for_those_who_used_it():
    plan = LINE.plan([0, 2], [3, 3])
    detour = LINE.replan(plan, [False, True, False, False, False, False])
    assert detour.searched == 1
    assert LINE.drive(detour, [0, 0], 999).trip_times[0] == 60


def test_no_way_through_means_never_arrived():
    detour = LINE.replan(LINE.plan([0], [3]), [False, False, True, False, False, False])
    assert LINE.drive(detour, [0], 999).trip_times == [-1]


def test_full_road_makes_cars_queue_but_all_arrive():
    # The last road fits one car and takes 70 seconds, so everyone queues on the roads before it
    city = roads((0, 1, 100, 10), (1, 2, 100, 10), (2, 3, 7, 0.1), (3, 0, 1000, 10))
    cars = 30
    day = city.drive(city.plan([0] * cars, [3] * cars), list(range(cars)), 7200, film_every=1)
    sizes, road, *_ = film(day)
    picture = np.repeat(np.arange(len(sizes)), sizes)
    most = [np.bincount(picture[road == r]).max() for r in range(3)]
    assert most == [14, 14, 1]   # 100 m / 7 m per car
    assert min(day.trip_times) > 0


def test_queues_are_first_come_first_served():
    city = roads((0, 1, 500, 10), (1, 2, 7, 0.1), (2, 0, 500, 10))
    cars = 40
    times = city.drive(city.plan([0] * cars, [2] * cars), list(range(cars)), 9999).trip_times
    out = [leave + trip for leave, trip in enumerate(times)]
    assert out == sorted(out)


def test_ring_of_full_roads_does_not_get_stuck():
    city = roads((0, 1, 7, 1), (1, 2, 7, 1), (2, 0, 7, 1))
    assert city.drive(city.plan([0, 1, 2], [2, 0, 1]), [0, 0, 0], 3600).trip_times == [14, 14, 14]


def test_matatu_stands_at_every_stage():
    plan = LINE.plan([0], [3], [[1, 2]])
    assert LINE.stages_served(plan) == [[0, 1, 2]]
    assert LINE.drive(plan, [0], 999).trip_times == [30 + 2 * 20]
    assert LINE.drive(plan, [0], 999, stage_time=0).trip_times == [30]


def test_matatu_skips_a_stage_that_is_cut_off():
    city = roads((0, 1, 100, 10), (1, 2, 100, 10), (1, 3, 100, 10), (0, 3, 100, 10), (2, 3, 100, 10))
    detour = city.replan(city.plan([0], [3], [[2]]), [False, True, False, False, False])
    assert detour.empty_road_times() == pytest.approx([10], abs=0.01)


def test_full_matatu_passes_people_who_then_take_the_next_one():
    plan = LINE.plan([0, 0], [2, 2], [[1], [1]])
    # Two seats. Three people wait at stage 0 and one at stage 1, all from the start.
    riders = Riders([0, 0, 0, 1], [0, 0, 0, 0], list(range(5)), 2)
    day = LINE.drive(plan, [0, 50], 999, riders=riders)
    assert day.trip_times == [40, 40]   # 10 driving, 20 at the stage, 10 driving
    assert day.arrived == [40, 40, 90, 90]
    assert day.boarded[:3] == [0, 0, 50]


def test_nobody_boards_before_reaching_the_stage():
    day = LINE.drive(LINE.plan([0], [2], [[1]]), [0], 999, riders=Riders([0, 1], [5, 25], list(range(5)), 9))
    assert day.boarded == [-1, 25]   # the first one missed it; the second came while it stood there
    assert day.arrived == [-1, 40]


def test_matatu_takes_a_shortcut_around_a_jam_but_keeps_its_stages():
    # After stage 1: straight on through 2 (120 s when empty) or round by 5 (125 s), then stage 3 and the end, 4
    city = roads((0, 1, 100, 10), (1, 2, 500, 10), (2, 3, 7, 0.1), (3, 4, 100, 10), (1, 5, 1000, 10), (5, 3, 250, 10))
    cars = 50   # they jam the straight road
    plan = city.plan([1] * cars + [0], [3] * cars + [4], [[]] * cars + [[1, 3]])
    riders = Riders([1, 3], [0, 0], list(range(6)), 9)
    trips = {smart: city.drive(plan, [0] * (cars + 1), 9999, [False] * cars + [smart], riders=riders)
             for smart in (True, False)}
    assert trips[True].trip_times[-1] == 10 + 20 + 125 + 20 + 10
    assert trips[False].trip_times[-1] > 800   # last in the queue
    assert min(trips[True].arrived) > 0   # both passengers were picked up


# LINE with a fast new road from 0 to 3 (5 seconds)
SHORTCUT = roads((0, 1, 100, 10), (1, 2, 100, 10), (2, 3, 100, 10), (1, 4, 200, 10), (4, 2, 200, 10), (3, 0, 500, 10),
                 (0, 3, 100, 20))


def test_new_road_is_only_for_those_it_helps():
    better = SHORTCUT.improve(LINE.plan([0, 1, 4], [3, 3, 3]))
    assert better.searched == 1
    day = SHORTCUT.drive(better, [0, 0, 0], 999)
    assert day.trip_times == [5, 20, 30]
    assert day.vehicles_on([False] * 6 + [True]) == 1
    assert day.vehicles_on([False, True] + [False] * 5) == 1   # road 1 -> 2, only the second car


def test_new_road_that_is_not_faster_changes_nothing():
    same = roads((0, 1, 100, 10), (1, 2, 100, 10), (2, 3, 100, 10), (1, 4, 200, 10), (4, 2, 200, 10), (3, 0, 500, 10),
                 (0, 3, 310, 10))
    assert same.improve(LINE.plan([0], [3])).searched == 0


def test_matatu_keeps_its_stages_when_there_is_a_new_road():
    better = SHORTCUT.improve(LINE.plan([0, 2], [3, 3], [[1], [0]]))
    assert SHORTCUT.stages_served(better) == [[0, 1], [2, 0]]
    assert better.searched == 1   # only the second one: from stage 0 to the end


def test_more_lanes_means_less_slowing_down():
    cars = 12
    one = City(3, [0, 1, 2], [1, 2, 0], [100.0] * 3, [10.0] * 3, [1.0] * 3)
    two = City(3, [0, 1, 2], [1, 2, 0], [100.0] * 3, [10.0] * 3, [2.0] * 3)
    plan = one.plan([0] * cars, [2] * cars)
    slow, fast = (max(city.drive(plan, [0] * cars, 999).trip_times) for city in (one, two))
    assert 20 < fast < slow


def rules(roads, light={}, turns=(), adjusts=False, first={}):
    """The rules for a city. `light` is {road: (which light, which of its turns)}, `turns` has the seconds of
    every turn of every light, and `first` is {road: the roads whose cars go first}."""
    return Junctions([light.get(e) for e in range(roads)], [list(t) for t in turns], [adjusts] * len(turns),
                     [first.get(e, []) for e in range(roads)])


def test_red_light_means_waiting_for_your_turn():
    # The car reaches the light, at the end of the first road, after 10 seconds. From there it needs 20 more.
    # Between two turns nobody goes for 5 seconds.
    plan = LINE.plan([0], [3])
    for turn, turns, seconds in ((0, (20, 35), 10 + 20), (1, (20, 35), 25 + 20), (0, (5, 50), 5 + 5 + 50 + 5 + 20)):
        assert LINE.drive(plan, [0], 999, junctions=rules(6, {0: (0, turn)}, [turns])).trip_times == [seconds]


def test_smart_light_does_not_wait_for_an_empty_road():
    # Its first turn may last 60 seconds, but nobody comes. The car stands at the light from second 9
    drive = lambda adjusts: LINE.drive(LINE.plan([0], [3]), [0], 999, junctions=rules(6, {0: (0, 1)}, [(60, 60)], adjusts))
    assert drive(False).trip_times == [65 + 20]
    assert drive(True).trip_times == [10 + 5 + 20]


# Two roads that cross at 2: a busy one, 0 -> 2 -> 3, and a side street, 1 -> 2 -> 4
CROSS = City(5, [0, 1, 2, 2, 3, 4], [2, 2, 3, 4, 0, 1], [1000.0] * 6, [10.0] * 6, [3.0] * 6)


def crossing(every, longest):
    """The second when the side street gets its turn, if a car comes on the busy road once `every` so many
    seconds and its turn lasts at most `longest`. The car in the side street gets to the light at second 159."""
    busy = list(range(0, 600, every))
    plan = CROSS.plan([0] * len(busy) + [1], [3] * len(busy) + [4])
    day = CROSS.drive(plan, busy + [60], 9999, film_every=1, junctions=rules(6, {0: (0, 0), 1: (0, 1)}, [(longest, 20)], True))
    sizes, road, _, _, car = film(day)
    picture = np.repeat(np.arange(len(sizes)), sizes)
    return int(picture[(car == len(busy)) & (road == 3)].min())


def test_smart_light_stays_green_while_cars_keep_coming():
    assert crossing(every=20, longest=300) <= 159 + 4 + 5 + 1   # soon there is a gap of 4 seconds, then the junction clears
    assert crossing(every=2, longest=300) == 300 + 5            # no gap, but the turn ends some time
    assert crossing(every=2, longest=200) == 200 + 5


def test_smart_light_moves_on_when_the_road_ahead_is_full():
    # 0 -> 2 -> 3 is stuck behind a road that fits one car and takes 700 seconds
    city = City(5, [0, 1, 2, 2, 3, 4], [2, 2, 3, 4, 0, 1], [500.0, 500.0, 7.0, 500.0, 500.0, 500.0],
                [10.0, 10.0, 0.01, 10.0, 10.0, 10.0], [1.0] * 6)
    plan = city.plan([0] * 5 + [1], [3] * 5 + [4])
    times = [city.drive(plan, [0] * 5 + [20], 9999, junctions=rules(6, {0: (0, 0), 1: (0, 1)}, [(600, 20)], adjusts)).trip_times[-1]
             for adjusts in (True, False)]
    assert times[0] <= 100 + 4 + 5 + 1
    assert times[1] > 500


def test_no_lights_and_no_roundabouts_changes_nothing():
    cars = 60
    plan = LINE.plan([0] * cars, [3] * cars)
    leave = [i // 2 for i in range(cars)]
    assert (LINE.drive(plan, leave, 999, junctions=rules(6)).trip_times == LINE.drive(plan, leave, 999).trip_times)


def test_at_a_green_light_every_lane_lets_a_car_go_every_two_seconds():
    for lanes, seconds in ((1, 2), (2, 1)):
        city = City(3, [0, 1, 2], [1, 2, 0], [700.0] * 3, [10.0] * 3, [float(lanes)] * 3)
        cars = 10   # they all wait for the green light at second 200
        day = city.drive(city.plan([0] * cars, [2] * cars), [0] * cars, 999, film_every=1,
                         junctions=rules(3, {0: (0, 1)}, [(195, 200)]))
        sizes, road, *_ = film(day)
        picture = np.repeat(np.arange(len(sizes)), sizes)
        across = [int((road[picture == t] == 1).sum()) for t in (199, 200, 200 + 4 * seconds, 200 + 9 * seconds)]
        assert across == [0, 1, 5, 10]


# A roundabout 1 -> 2 -> 3 -> 1, one road onto it (0 -> 1) and one off it (2 -> 4); 3 also has a road onto it (5 -> 3)
ROUND = roads((1, 2, 40, 10), (2, 3, 40, 10), (3, 1, 40, 10), (0, 1, 100, 10), (2, 4, 100, 10), (5, 3, 60, 10), (4, 0, 100, 10),
              (4, 5, 100, 10))


def test_cars_on_a_roundabout_go_first():
    # The first car reaches the roundabout just before three others come past on it, two seconds apart.
    # That is too close to go in between, so it has to let all three go.
    leave = np.array([0, 0, 2, 4])
    plan = ROUND.plan([0, 5, 5, 5], [4] * 4)
    free, fair = (leave + ROUND.drive(plan, leave.tolist(), 999, junctions=rules(8, first=first)).trip_times
                  for first in ({}, {3: [2], 5: [1]}))
    assert free.argmin() == 0
    assert fair.argmax() == 0
    assert (fair[1:] <= free[1:] + 1).all()   # and those three just drive on


def test_nobody_waits_at_an_empty_roundabout():
    plan = ROUND.plan([0], [4])
    assert ROUND.drive(plan, [0], 999, junctions=rules(8, first={3: [2], 5: [1]})).trip_times == [24]


def test_lights_that_are_never_green_together_cannot_hold_a_ring_forever():
    city = roads((0, 1, 7, 1), (1, 2, 7, 1), (2, 0, 7, 1))
    for adjusts in (False, True):
        lights = rules(3, {0: (0, 0), 1: (0, 1), 2: (0, 2)}, [(30, 30, 30)], adjusts)
        assert min(city.drive(city.plan([0, 1, 2], [2, 0, 1]), [0, 0, 0], 3600, junctions=lights).trip_times) > 0


def test_wrong_input_is_refused():
    with pytest.raises(ValueError):
        Junctions([(0, 2)], [[30, 30]], [True], [[]])   # there is no third turn
    with pytest.raises(ValueError):
        Junctions([None], [[30, 0]], [True], [[]])      # a turn of no time at all
    with pytest.raises(ValueError):
        LINE.drive(LINE.plan([0], [3]), [0], 999, junctions=rules(5))
    with pytest.raises(ValueError):
        LINE.plan([0], [99])
    with pytest.raises(ValueError):
        LINE.drive(LINE.plan([0], [3]), [0, 0], 999)
    with pytest.raises(ValueError):
        LINE.improve(SHORTCUT.plan([0], [3]))
