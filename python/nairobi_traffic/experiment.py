"""The "what if": one normal morning, and the same morning after something changed in the city."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

import numpy as np

from . import film, morning
from .changes import make_change

LIMIT = 4 * 3600   # stop the day after 4 hours
ON_TIME = 3600     # a good trip takes at most an hour
# Closing a street that hardly anyone uses still moves the "within an hour" share, by up to 1 point for
# cars and 5.6 for passengers (12 runs), because one car that turns elsewhere changes who queues where,
# and when the lights change. Changes smaller than this mean nothing.
CHANCE = {"car": 0.015, "passenger": 0.06}


@dataclass(frozen=True)
class Question:
    road: str = "Jogoo Road"
    cars: int = 20_000
    people: int = 10_000   # matatu passengers; 0 = no matatus either
    smart: int = 50        # % of car drivers who avoid jams
    seed: int = 1          # another number = other random trips
    what: str = "close"    # "close" or "widen" the road, "build" a new one, or fix all broken "lights"
    lanes: int = 1         # in each direction: the extra ones to widen, or those of the new road
    start: tuple = None    # where a new road begins and ends, as (longitude, latitude)
    end: tuple = None

    def same_trips(self, other):
        """Do the same people travel at the same time? Then the normal day is the same too."""
        return all(getattr(self, x) == getattr(other, x) for x in ("cars", "people", "smart", "seed"))


class OneDay:
    """One simulated morning. Times are in seconds; -1 means never arrived."""

    def __init__(self, roads, vehicles, people, trips, film_every):
        cars = vehicles.cars
        self.trips = trips
        self.stages = roads.city.stages_served(trips)
        riders = None
        if len(people.home):
            riders, self.at_stage = morning.go_to_stages(roads, people, self.stages)
        else:
            self.at_stage = np.empty(0)
        day = roads.city.drive(trips, vehicles.depart, LIMIT, vehicles.smart,
                               riders=riders, film_every=film_every, junctions=roads.junctions)
        self.raw = day
        self.film = film.develop(roads, day, cars) if film_every else None
        times = np.array(day.trip_times)
        self.car, self.matatu = times[:cars], times[cars:]
        self.boarded, arrived = np.array(day.boarded), np.array(day.arrived)
        # A passenger's trip runs from their front door to town: walk, wait, ride
        self.passenger = np.where(arrived >= 0, arrived - people.leave, -1)
        self.wait = np.where(self.boarded >= 0, self.boarded - self.at_stage, -1)


class Answer:
    """Works out a question. Give it an earlier answer about the same trips (`earlier`) and it
    reuses the normal day, which halves the work."""

    def __init__(self, question, roads, film_every=0, earlier=None):
        self.question = question
        self.change = make_change(roads, question)

        def changed_day(plan):
            return OneDay(self.change.roads, self.vehicles, self.people, self.change.replan(plan), film_every)

        if earlier and question.same_trips(earlier.question):
            self.vehicles, self.people, self.normal = earlier.vehicles, earlier.people, earlier.normal
            self.changed = changed_day(self.normal.trips)
            return
        self.vehicles = v = morning.drivers(roads, question.cars, question.seed, question.smart)
        self.people = morning.passengers(roads, question.people, question.seed)
        morning.add_matatus(roads, v, self.people)
        plan = roads.city.plan(v.start, v.end, v.via)
        # Rust lets go of Python while it drives, so both days can run at the same time
        with ThreadPoolExecutor(2) as pool:
            normal = pool.submit(OneDay, roads, v, self.people, plan, film_every)
            changed = pool.submit(changed_day, plan)
            self.normal, self.changed = normal.result(), changed.result()

    def compare(self, what):
        return compare(getattr(self.normal, what), getattr(self.changed, what))

    def everyone(self):
        """Per person instead of per vehicle: one person in each car, plus all passengers."""
        return compare(*(np.concatenate([day.car, day.passenger]) for day in (self.normal, self.changed)))

    def summary(self):
        stops = [sum(map(len, day.stages)) for day in (self.normal, self.changed)]
        groups = {group: self.compare(group) for group in CHANCE}
        return {
            "question": asdict(self.question),
            "title": self.change.title,
            "everyone": self.everyone(),
            **groups,
            "wait": self.compare("wait"),
            "matatu": self.compare("matatu"),
            "gain": gain(groups),
            "chance": CHANCE,
            "used": {"normal": self.normal.raw.vehicles_on(self.change.where.tolist()),
                     "changed": self.changed.raw.vehicles_on(self.change.where.tolist())},
            "stops_missed": 1 - stops[1] / stops[0] if stops[0] else 0,
        }


def gain(groups):
    """How many more people arrive within an hour thanks to the change; below zero = fewer.
    Every group is judged on its own, and only counts if its change is too big to be chance."""
    total = 0
    for group, limit in CHANCE.items():
        x = groups[group]
        change = x["changed"]["on_time"] - x["normal"]["on_time"] if x else 0
        if abs(change) >= limit:
            total += round(change * x["count"])
    return total


def compare(normal, changed):
    """The same trips on both days. The averages are in minutes and can only use people who arrived
    on both days, so look at "on time" too: there, everyone who never arrived counts as late."""
    if len(normal) == 0:
        return None
    both = (normal >= 0) & (changed >= 0)
    result = {"count": len(normal)}
    for name, times in (("normal", normal), ("changed", changed)):
        result[name] = {
            "minutes": float(times[both].mean() / 60) if both.any() else None,
            "on_time": float(((times >= 0) & (times <= ON_TIME)).mean()),
            "never": int((times < 0).sum()),
        }
    return result
