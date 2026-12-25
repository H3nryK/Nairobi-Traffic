"""The "what if": one normal morning, and the same morning with a road closed."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace

import numpy as np

from . import film, morning

LIMIT = 4 * 3600   # stop the day after 4 hours
ON_TIME = 3600     # a good trip takes at most an hour
# Closing a street that hardly anyone uses still moves the "within an hour" share by 1 to 2 points,
# because one car that turns elsewhere changes who queues where. Smaller changes mean nothing.
CHANCE = 0.02


@dataclass(frozen=True)
class Question:
    road: str = "Jogoo Road"
    cars: int = 20_000
    people: int = 10_000   # matatu passengers; 0 = no matatus either
    smart: int = 50        # % of car drivers who avoid jams
    seed: int = 1          # another number = other random trips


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
                               riders=riders, film_every=film_every)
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
        self.question, self.roads = question, roads
        self.closed = roads.called(question.road)
        if earlier and replace(earlier.question, road=question.road) == question:
            self.vehicles, self.people, self.normal = earlier.vehicles, earlier.people, earlier.normal
            self.shut = self.close(film_every)
            return
        self.vehicles = morning.drivers(roads, question.cars, question.seed, question.smart)
        self.people = morning.passengers(roads, question.people, question.seed)
        morning.add_matatus(roads, self.vehicles, self.people)
        v = self.vehicles
        plan = roads.city.plan(v.start, v.end, v.via)
        # Rust lets go of Python while it drives, so both days can run at the same time
        with ThreadPoolExecutor(2) as pool:
            normal = pool.submit(OneDay, roads, v, self.people, plan, film_every)
            shut = pool.submit(self.close, film_every, plan)
            self.normal, self.shut = normal.result(), shut.result()

    def close(self, film_every, plan=None):
        """The same trips with the road closed."""
        detour = self.roads.city.replan(plan or self.normal.trips, self.closed.tolist())
        return OneDay(self.roads, self.vehicles, self.people, detour, film_every)

    def compare(self, what):
        return compare(getattr(self.normal, what), getattr(self.shut, what))

    def everyone(self):
        """Per person instead of per vehicle: one person in each car, plus all passengers."""
        return compare(*(np.concatenate([day.car, day.passenger]) for day in (self.normal, self.shut)))

    def summary(self):
        stops = [sum(map(len, day.stages)) for day in (self.normal, self.shut)]
        return {
            "question": asdict(self.question),
            "everyone": self.everyone(),
            "car": self.compare("car"),
            "passenger": self.compare("passenger"),
            "wait": self.compare("wait"),
            "matatu": self.compare("matatu"),
            "rerouted": self.shut.trips.searched,
            "stops_missed": 1 - stops[1] / stops[0] if stops[0] else 0,
            "closed_roads": int(self.closed.sum()),
            "chance": CHANCE,
        }


def compare(normal, closed):
    """The same trips on both days. The averages are in minutes and can only use people who arrived
    on both days, so look at "on time" too: there, everyone who never arrived counts as late."""
    if len(normal) == 0:
        return None
    both = (normal >= 0) & (closed >= 0)
    result = {"count": len(normal)}
    for name, times in (("normal", normal), ("closed", closed)):
        result[name] = {
            "minutes": float(times[both].mean() / 60) if both.any() else None,
            "on_time": float(((times >= 0) & (times <= ON_TIME)).mean()),
            "never": int((times < 0).sum()),
        }
    return result
