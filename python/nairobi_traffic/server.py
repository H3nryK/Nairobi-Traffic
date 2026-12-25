"""The website behind `nairobi serve`: the page asks, this file passes it on to the simulator."""
import threading
import webbrowser
from collections import OrderedDict
from dataclasses import astuple
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .experiment import Answer, Question
from .film import EVERY
from .roads import RoadMap

PAGE = Path(__file__).resolve().parents[2] / "web" / "dist"
KEEP = 4   # finished answers to remember; each holds about 20 MB of film


class Ask(BaseModel):
    """What the page may ask, with limits a normal computer can handle."""
    road: str = Field(min_length=1, max_length=200)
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
        return {"road": name, "lines": roads.lines(find(name))}

    @app.post("/api/answer")
    def answer(ask: Ask):
        """Simulate both days. Takes about half a minute, less for a question on the same trips."""
        find(ask.road)
        question = Question(**ask.model_dump())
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
                "films": {"normal": done.normal.film.counts.tolist(), "closed": done.shut.film.counts.tolist()}}

    @app.get("/api/film")
    def film(id: str, day: str):
        """The dots of one day, as raw numbers: longitude, latitude, longitude, latitude..."""
        if id not in answers or day not in ("normal", "closed"):
            raise HTTPException(404, "That film is gone. Run the question again.")
        done = answers[id]
        dots = (done.normal if day == "normal" else done.shut).film.dots
        return Response(dots.astype("<f4").tobytes(), media_type="application/octet-stream")

    def find(name):
        try:
            return roads.called(name)
        except ValueError as problem:
            raise HTTPException(404, str(problem))

    if PAGE.exists():
        app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def start(port):
    if not PAGE.exists():
        raise SystemExit("The page is not built yet. Run: cd web && npm install && npm run build")
    print("Loading the map...")
    roads = RoadMap()
    roads.city
    address = f"http://127.0.0.1:{port}"
    print(f"Open {address} (Ctrl+C to stop)")
    threading.Timer(1, webbrowser.open, [address]).start()
    uvicorn.run(make_app(roads), host="127.0.0.1", port=port, log_level="warning")   # only this computer can reach it
