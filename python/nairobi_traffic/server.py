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

from .changes import make_change
from .experiment import Answer, Question
from .film import EVERY
from .roads import RoadMap

PAGE = Path(__file__).resolve().parents[2] / "web" / "dist"
DAYS = ("normal", "changed")
KEEP = 4   # finished answers to remember; each holds about 20 MB of film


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


def make_app(roads):
    app = FastAPI(title="Nairobi traffic")
    answers = OrderedDict()
    busy = threading.Lock()   # one simulation at a time: each one already uses every core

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
        """Simulate both days. Takes about half a minute, less for a question on the same trips."""
        question = Question(**ask.model_dump())
        check(make_change, roads, question)   # say so now if it makes no sense, not after the wait
        key = "-".join(map(str, astuple(question)))
        with busy:
            if key not in answers:
                earlier = next(reversed(answers.values()), None)
                answers[key] = Answer(question, roads, EVERY, earlier)
                if len(answers) > KEEP:
                    answers.popitem(last=False)
            answers.move_to_end(key)
            done = answers[key]
        return {"id": key, "every": EVERY, **done.summary(),
                "lines": done.change.roads.lines(done.change.where),
                "films": {day: getattr(done, day).film.counts.tolist() for day in DAYS}}

    @app.get("/api/film")
    def film(id: str, day: str):
        """The dots of one day, as raw numbers: longitude, latitude, longitude, latitude..."""
        if id not in answers or day not in DAYS:
            raise HTTPException(404, "That film is gone. Run the question again.")
        dots = getattr(answers[id], day).film.dots
        return Response(dots.astype("<f4").tobytes(), media_type="application/octet-stream")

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
