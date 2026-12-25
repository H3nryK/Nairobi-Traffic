"""The Python half: road names, places on the map, and the whole experiment on a mini Nairobi."""
import numpy as np
import pytest

from nairobi_traffic.experiment import Answer, Question, compare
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
    closed = np.flatnonzero(answer.closed)
    for day in (answer.normal, answer.shut):
        used = {e for lon, lat in ((day.film.dots[:, 0], day.film.dots[:, 1]),)
                for e in np.flatnonzero(np.abs(lat - town.y[town.u[closed[0]]]) < 1e-6)}
        # Crossing cars stand exactly on the line only at a junction
        on_it = [i for i in used if np.abs(town.x - day.film.dots[i, 0]).min() > 1e-4]
        assert bool(on_it) == (day is answer.normal)


def test_film_has_a_dot_for_every_vehicle(answer):
    film = answer.normal.film
    assert film.counts.sum() == len(film.dots)
    assert film.counts[:, 3].max() > 0   # matatus


def test_same_question_gives_the_same_answer(town, answer):
    assert Answer(SMALL, town).summary() == answer.summary()


def test_reusing_the_normal_day_changes_nothing(town, answer):
    other = Question("Avenue 12", cars=800, people=400)
    assert Answer(other, town, earlier=answer).summary() == Answer(other, town).summary()


def test_cars_only(town):
    result = Answer(Question("Street 8", cars=300, people=0), town).summary()
    assert result["passenger"] is None and result["matatu"] is None
    assert result["everyone"] == result["car"]


def test_people_who_never_arrive_count_as_late():
    result = compare(np.array([600, 1200, 1800]), np.array([600, 1800, -1]))
    assert result["normal"] == {"minutes": 15, "on_time": 1, "never": 0}
    assert result["closed"] == {"minutes": 20, "on_time": 2 / 3, "never": 1}
