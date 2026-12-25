"""What the web page asks for, and what it gets back."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from nairobi_traffic.server import make_app

ASK = {"road": "Street 8", "cars": 500, "people": 200, "smart": 50, "seed": 1}


@pytest.fixture(scope="module")
def page(town):
    return TestClient(make_app(town))


def test_finding_a_road(page, town):
    assert "Avenue 3" in page.get("/api/roads").json()
    spot = town.point_on(np.array([0]), np.array([0.5]))[0]
    assert page.get("/api/road-at", params={"lon": spot[0], "lat": spot[1]}).json() == {"road": town.name[0]}
    assert len(page.get("/api/road", params={"name": "Street 8"}).json()["lines"]) == 68
    assert page.get("/api/road", params={"name": "Broadway"}).status_code == 404


def test_answer_and_films(page):
    answer = page.post("/api/answer", json=ASK).json()
    assert answer["car"]["count"] == 500
    for day in ("normal", "closed"):
        film = page.get("/api/film", params={"id": answer["id"], "day": day})
        assert len(film.content) == np.sum(answer["films"][day]) * 8   # two 4-byte numbers per dot
    assert page.post("/api/answer", json=ASK).json() == answer


def test_only_a_few_answers_are_kept(page):
    first = page.post("/api/answer", json=ASK).json()["id"]
    for column in range(4):
        page.post("/api/answer", json={**ASK, "road": f"Avenue {column}"})
    assert page.get("/api/film", params={"id": first, "day": "normal"}).status_code == 404


def test_bad_questions_are_refused(page):
    assert page.post("/api/answer", json={**ASK, "road": "Broadway"}).status_code == 404
    assert page.post("/api/answer", json={**ASK, "cars": 10_000_000}).status_code == 422
