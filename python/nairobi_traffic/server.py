"""The website behind `nairobi serve`: the page asks, this file passes it on to the simulator."""
import threading
import webbrowser
from collections import OrderedDict
from dataclasses import astuple
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ._engine import Stop
from .changes import make_change
from .experiment import TOGETHER, Mornings, Question
from .film import EVERY
from .roads import RoadMap

PAGE = Path(__file__).resolve().parents[2] / "web" / "dist"
KEEP = 8   # answers to remember; each holds about 20 MB of film


class Ask(BaseModel):
    """What the page may ask, with limits a normal computer can handle."""
    what: Literal["close", "widen", "build", "lights"] = "close"
    road: str = Field("", max_length=200)
    lanes: int = Field(1, ge=1, le=4)
    start: tuple[float, float] | None = None
    end: tuple[float, float] | None = None
    cars: int = Field(20_000, ge=100, le=60_000)
    people: int = Field(10_000, ge=0, le=40_000)
    smart: int = Field(50, ge=0, le=100)
    seed: int = Field(1, ge=0, le=1_000_000)
    mornings: int = Field(1, ge=1, le=10)   # how many to take the average of
    have: int = Field(0, ge=0)              # how many of them the page has already


def make_app(roads):
    app = FastAPI(title="Nairobi traffic")
    answers = OrderedDict()
    known = {}   # the normal days of the latest trips, for the next question about them
    busy = threading.Lock()   # one simulation at a time: each one already uses every core
    latest = Stop()           # ends the question that came last, when there is a newer one

    @app.get("/api/roads")
    def road_names():
        return roads.road_names

    @app.get("/api/road-at")
    def road_at(lon: float, lat: float, within: float = 60):
        """The road someone clicked on, at most `within` metres away."""
        return {"road": roads.name_at(lon, lat, min(within, 900))}

    @app.get("/api/road")
    def road_shape(name: str):
        """The lines of one road, to draw on the map."""
        return {"road": name, "lines": roads.lines(check(roads.called, name))}

    @app.get("/api/lights")
    def lights():
        """The traffic lights to draw on the map, and whether they work."""
        return [{"name": light.name, "lon": light.lon, "lat": light.lat, "state": light.state} for light in roads.lights]

    @app.get("/api/junction-at")
    def junction_at(lon: float, lat: float, within: float = 500):
        """Where a new road would join the others, if someone points here. None if nowhere near."""
        n = roads.junction_at(lon, lat, min(within, 1500))
        return n if n is None else {"lon": roads.x[n], "lat": roads.y[n], "place": roads.describe(n)}

    @app.post("/api/answer")
    def answer(ask: Ask):
        """The average so far, if that is more than the page has. If not, simulate the next few mornings.
        The page asks again until it has as many `mornings` as it wants, so it never has to wait long.
        A new question ends the one that is still running."""
        nonlocal latest
        question = Question(**ask.model_dump(exclude={"mornings", "have"}))
        check(make_change, roads, question)   # say so now if it makes no sense, not after the wait
        key = "-".join(map(str, astuple(question)))
        latest.set()
        latest = stop = Stop()
        with busy:
            if key not in answers:
                if question.trips not in known:
                    known.clear()
                answers[key] = Mornings(question, roads, EVERY, known)
                if len(answers) > KEEP:
                    answers.popitem(last=False)
            answers.move_to_end(key)
            found = answers[key]
            ready = len(found.done)
            if ready <= ask.have:
                try:
                    for _ in found.run(min(ready + TOGETHER, ask.mornings) if ready else 1, stop):
                        pass
                except InterruptedError:
                    raise HTTPException(409, "A newer question took over. Run this one again.")
        return {"id": key, "every": EVERY, **found.summary(ask.mornings),
                "lines": found.change.roads.lines(found.change.where),
                "films": {day: film.counts.tolist() for day, film in found.films.items()}}

    @app.get("/api/film")
    def film(id: str, day: Literal["normal", "changed"]):
        """The dots of one day, as raw numbers: longitude, latitude, longitude, latitude..."""
        if id not in answers or not answers[id].films:
            raise HTTPException(404, "That film is gone. Run the question again.")
        return Response(answers[id].films[day].dots.astype("<f4").tobytes(), media_type="application/octet-stream")

    def check(work, *asked):
        """Turns a question that makes no sense into an answer the page can show."""
        try:
            return work(*asked)
        except ValueError as problem:
            raise HTTPException(400, str(problem))

    if PAGE.exists():
        app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def start(port):
    if not PAGE.exists():
        raise SystemExit("The page is not built yet. Run: cd web && npm install && npm run build")
    print("Loading the map...")
    roads = RoadMap()
    roads.city, roads.junctions   # built now, so the first question does not have to wait for them
    address = f"http://127.0.0.1:{port}"
    print(f"Open {address} (Ctrl+C to stop)")
    threading.Timer(1, webbrowser.open, [address]).start()
    uvicorn.run(make_app(roads), host="127.0.0.1", port=port, log_level="warning")   # only this computer can reach it
