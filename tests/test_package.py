"""The Python half: road names, places on the map, and the whole experiment on a mini Nairobi."""
import numpy as np
import pytest

from nairobi_traffic.changes import make_change
from nairobi_traffic.experiment import Answer, Question, compare, gain
from nairobi_traffic.places import ESTATES, find_place
from nairobi_traffic.roads import split_name

SMALL = Question("Street 8", cars=800, people=400)


@pytest.fixture(scope="module")
def answer(town):
    return Answer(SMALL, town, film_every=30)


def test_names():
    assert split_name("nan") == []
    assert split_name("Juja Road") == ["Juja Road"]
    assert split_name("['Juja Road', \"Murang'a Road\"]") == ["Juja Road", "Murang'a Road"]


def test_exact_name_wins_over_part_of_a_name(town):
    assert set(town.name[town.called("Street 1")]) == {"Street 1"}
    assert set(town.name[town.called("street 2")]) == {"Street 2", *(f"Street {n}" for n in range(20, 25))}
    with pytest.raises(ValueError):
        town.called("Broadway")


def test_points_on_roads(town):
    road = np.array([0, 5, 9])
    start, middle, end = (town.point_on(road, np.full(3, along)) for along in (0, 0.5, 1))
    assert np.allclose(start[:, 0], town.x[town.u[road]])
    assert np.allclose(end[:, 1], town.y[town.v[road]])
    assert np.allclose(middle, (start + end) / 2)
    assert town.name_at(*middle[1]) == town.name[5]
    assert town.name_at(36.5, -1.0) is None


def test_everyone_gets_to_town_on_a_normal_day(answer):
    assert (answer.normal.car >= 0).all()
    assert (answer.normal.matatu >= 0).all()
    assert (answer.normal.passenger >= 0).mean() > 0.95
    assert answer.summary()["everyone"]["count"] == 1200


def test_nobody_drives_on_the_closed_road(town, answer):
    closed = np.flatnonzero(answer.change.where)
    for day in (answer.normal, answer.changed):
        used = {e for lon, lat in ((day.film.dots[:, 0], day.film.dots[:, 1]),)
                for e in np.flatnonzero(np.abs(lat - town.y[town.u[closed[0]]]) < 1e-6)}
        # Crossing cars stand exactly on the line only at a junction
        on_it = [i for i in used if np.abs(town.x - day.film.dots[i, 0]).min() > 1e-4]
        assert bool(on_it) == (day is answer.normal)
    used = answer.summary()["used"]
    assert used["normal"] > 0 and used["changed"] == 0


def test_film_has_a_dot_for_every_vehicle(answer):
    film = answer.normal.film
    assert film.counts.sum() == len(film.dots)
    assert film.counts[:, 3].max() > 0   # matatus


def test_same_question_gives_the_same_answer(town, answer):
    assert Answer(SMALL, town).summary() == answer.summary()


@pytest.mark.parametrize("what", ["close", "widen"])
def test_reusing_the_normal_day_changes_nothing(town, answer, what):
    other = Question("Avenue 12", cars=800, people=400, what=what)
    assert Answer(other, town, earlier=answer).summary() == Answer(other, town).summary()


def test_wider_road(town):
    where = town.called("Street 8")
    wide = town.with_lanes(where, 2)
    assert set(wide.lanes[where]) == {3} and set(wide.lanes[~where]) == {1}
    assert set(town.lanes) == {1}   # the real map stays as it is
    crowd = Question("Street 8", cars=6000, people=0, what="widen", lanes=3)
    result = Answer(crowd, town).summary()
    assert result["title"] == "Street 8 with 3 more lanes"
    assert result["everyone"]["changed"]["minutes"] < result["everyone"]["normal"]["minutes"]


def test_new_road(town, answer):
    ends = [(ESTATES["Umoja"].lon, ESTATES["Umoja"].lat), find_place("town")]
    question = Question("", cars=800, people=400, what="build", lanes=2, start=ends[0], end=ends[1])
    built = Answer(question, town, film_every=30, earlier=answer)
    after = built.change.roads
    assert len(after.u) == len(town.u) + 2 and after.nodes == town.nodes
    assert after.length[-1] == pytest.approx(np.hypot(0.068 * 111_300, 0.002 * 110_600), rel=0.1)
    result = built.summary()
    assert result["title"].startswith("New 7.") and " road, Avenue " in result["title"]
    assert result["used"]["normal"] == 0 and result["used"]["changed"] > 50
    assert result["everyone"]["changed"]["minutes"] < result["everyone"]["normal"]["minutes"]
    # Dots on the new road lie on the straight line between its ends
    line = after.lines(built.change.where)
    assert len(line) == 2 and line[0] == line[1][::-1]


def test_fixing_the_lights(town, answer):
    fixed = Answer(Question("", cars=800, people=400, what="lights"), town, earlier=answer)
    assert fixed.change.title == "2 broken lights fixed"   # one with police, one without
    assert [light.state for light in town.lights] == ["works", "police", "off"]   # the real map stays as it is
    assert {light.state for light in fixed.change.roads.lights} == {"works"}
    assert fixed.change.where.sum() == 8   # two crossings of four roads
    result = fixed.summary()
    assert result["used"]["normal"] > 0 and result["everyone"]["changed"]["never"] == 0
    with pytest.raises(ValueError, match="work already"):
        make_change(fixed.change.roads, fixed.question)


def test_questions_that_make_no_sense(town):
    here = (36.822, -1.286)
    for question in (Question("Broadway"), Question("Street 8", what="paint"), Question("", what="build"),
                     Question("", what="build", start=here, end=here)):
        with pytest.raises(ValueError):
            make_change(town, question)


def test_places_and_junctions(town):
    assert find_place("kibera") == (36.775, -1.306)
    assert find_place("36.9, -1.25") == (36.9, -1.25)
    with pytest.raises(ValueError):
        find_place("Atlantis")
    assert town.junction_at(town.x[40] + 0.0005, town.y[40]) == 40
    assert town.junction_at(36.5, -1.0) is None
    assert town.describe(40) in (f"Street {40 // 35}", f"Avenue {40 % 35}")


def test_cars_only(town):
    result = Answer(Question("Street 8", cars=300, people=0), town).summary()
    assert result["passenger"] is None and result["matatu"] is None
    assert result["everyone"] == result["car"]


def test_small_changes_do_not_count():
    def group(before, after, count=1000):
        return {"count": count, "normal": {"on_time": before}, "changed": {"on_time": after}}

    assert gain({"car": group(0.90, 0.91), "passenger": group(0.40, 0.42)}) == 0
    assert gain({"car": group(0.90, 0.86), "passenger": group(0.40, 0.42)}) == -40   # only the drivers
    assert gain({"car": group(0.90, 0.86), "passenger": group(0.40, 0.48)}) == 40
    assert gain({"car": group(0.80, 0.90), "passenger": None}) == 100


def test_people_who_never_arrive_count_as_late():
    result = compare(np.array([600, 1200, 1800]), np.array([600, 1800, -1]))
    assert result["normal"] == {"minutes": 15, "on_time": 1, "never": 0}
    assert result["changed"] == {"minutes": 20, "on_time": 2 / 3, "never": 1}
