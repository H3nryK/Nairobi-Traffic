"""What the web page asks for, and what it gets back."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from nairobi_traffic.server import KEEP, make_app

ASK = {"road": "Street 8", "cars": 500, "people": 200, "smart": 50, "seed": 1}


@pytest.fixture(scope="module")
def page(town):
    return TestClient(make_app(town))


def test_finding_a_road(page, town):
    assert "Avenue 3" in page.get("/api/roads").json()
    spot = town.point_on(np.array([0]), np.array([0.5]))[0]
    assert page.get("/api/road-at", params={"lon": spot[0], "lat": spot[1]}).json() == {"road": town.name[0]}
    assert len(page.get("/api/road", params={"name": "Street 8"}).json()["lines"]) == 68
    assert page.get("/api/road", params={"name": "Broadway"}).status_code == 400


def test_lights(page, town):
    lights = page.get("/api/lights").json()
    assert [light["state"] for light in lights] == ["works", "police", "off"]
    assert (lights[0]["name"], lights[0]["lat"]) == ("Light 6", town.lights[0].lat)


def test_answer_and_films(page):
    answer = page.post("/api/answer", json=ASK).json()
    assert answer["car"]["count"] == 500
    for day in ("normal", "changed"):
        film = page.get("/api/film", params={"id": answer["id"], "day": day})
        assert len(film.content) == np.sum(answer["films"][day]) * 8   # two 4-byte numbers per dot
    assert page.post("/api/answer", json=ASK).json() == answer


def test_the_average_grows_by_a_few_mornings_at_a_time(page):
    question = {**ASK, "seed": 7, "mornings": 4}
    first, second, third = (page.post("/api/answer", json={**question, "have": have}).json() for have in (0, 1, 3))
    assert [x["mornings"] for x in (first, second, third)] == [1, 3, 4]
    assert first["id"] == third["id"] and first["films"] == third["films"]   # the film stays the first morning's
    assert len(third["each"]) == 4
    assert third["chance"]["car"] == first["chance"]["car"] / 2
    assert page.post("/api/answer", json=question).json() == third   # someone who has nothing gets all at once
    assert page.post("/api/answer", json={**question, "mornings": 1}).json() == first
    assert page.post("/api/answer", json={**question, "road": "Avenue 3"}).json()["mornings"] == 1


def test_building_a_road(page):
    ends = [page.get("/api/junction-at", params={"lon": lon, "lat": -1.284}).json() for lon in (36.89, 36.822)]
    assert ends[0]["place"].startswith(("Street", "Avenue"))
    assert page.get("/api/junction-at", params={"lon": 36.5, "lat": -1}).json() is None
    question = {**ASK, "what": "build", "road": "", "lanes": 2,
                "start": [ends[0]["lon"], ends[0]["lat"]], "end": [ends[1]["lon"], ends[1]["lat"]]}
    answer = page.post("/api/answer", json=question).json()
    assert answer["lines"][0] == [[round(x, 6) for x in question["start"]], [round(x, 6) for x in question["end"]]]
    assert answer["used"]["changed"] > answer["used"]["normal"] == 0
    assert page.get("/api/film", params={"id": answer["id"], "day": "changed"}).status_code == 200


def test_fixing_the_lights(page):
    answer = page.post("/api/answer", json={**ASK, "what": "lights", "road": ""}).json()
    assert answer["title"] == "2 broken lights fixed"
    assert page.get("/api/film", params={"id": answer["id"], "day": "changed"}).status_code == 200


def test_only_a_few_answers_are_kept(page):
    first = page.post("/api/answer", json=ASK).json()["id"]
    for column in range(KEEP):
        page.post("/api/answer", json={**ASK, "road": f"Avenue {column}"})
    assert page.get("/api/film", params={"id": first, "day": "normal"}).status_code == 404


def test_bad_questions_are_refused(page):
    assert page.post("/api/answer", json={**ASK, "road": "Broadway"}).status_code == 400
    assert page.post("/api/answer", json={**ASK, "what": "build"}).status_code == 400
    assert page.post("/api/answer", json={**ASK, "what": "paint"}).status_code == 422
    assert page.post("/api/answer", json={**ASK, "lanes": 50}).status_code == 422
    assert page.post("/api/answer", json={**ASK, "mornings": 0}).status_code == 422
    assert page.post("/api/answer", json={**ASK, "cars": 10_000_000}).status_code == 422
