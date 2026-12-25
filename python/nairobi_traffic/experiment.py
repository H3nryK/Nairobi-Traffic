"""The "what if": one normal morning, and the same morning after something changed in the city."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace

import numpy as np

from . import film, morning
from ._engine import Stop
from .changes import make_change

LIMIT = 4 * 3600   # stop the day after 4 hours
ON_TIME = 3600     # a good trip takes at most an hour
# Closing a street that hardly anyone uses still moves the "within an hour" share of one morning, by up to
# 1 point for cars and 5.6 for passengers (12 runs), because one car that turns elsewhere changes who
# queues where, and when the lights change. Changes smaller than this mean nothing.
# On average over several mornings luck cancels out: 4 mornings halve these limits, 9 leave a third.
CHANCE = {"car": 0.015, "passenger": 0.06}
APART = 1000   # the mornings of seed 1 are 1, 1001, 2001...: never the same ones as those of seed 2
TOGETHER = 2   # mornings to work out at the same time; more is hardly faster on 8 cores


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

    @property
    def trips(self):
        """If these are the same, the same people travel at the same time: the normal day is the same too."""
        return self.cars, self.people, self.smart, self.seed


class OneDay:
    """One simulated morning. Times are in seconds; -1 means never arrived."""

    def __init__(self, roads, vehicles, people, trips, film_every, stop):
        cars = vehicles.cars
        self.trips = trips
        self.stages = roads.city.stages_served(trips)
        riders = None
        if len(people.home):
            riders, self.at_stage = morning.go_to_stages(roads, people, self.stages)
        else:
            self.at_stage = np.empty(0)
        day = roads.city.drive(trips, vehicles.depart, LIMIT, vehicles.smart,
                               riders=riders, film_every=film_every, junctions=roads.junctions, stop=stop)
        self.raw = day
        self.film = film.develop(roads, day, cars) if film_every else None
        times = np.array(day.trip_times)
        self.car, self.matatu = times[:cars], times[cars:]
        self.boarded, arrived = np.array(day.boarded), np.array(day.arrived)
        # A passenger's trip runs from their front door to town: walk, wait, ride
        self.passenger = np.where(arrived >= 0, arrived - people.leave, -1)
        self.wait = np.where(self.boarded >= 0, self.boarded - self.at_stage, -1)


class Trips:
    """Everyone who travels on one morning, and how that goes on a normal day."""

    def __init__(self, question, roads):
        self.vehicles = v = morning.drivers(roads, question.cars, question.seed, question.smart)
        self.people = morning.passengers(roads, question.people, question.seed)
        morning.add_matatus(roads, v, self.people)
        self.plan = roads.city.plan(v.start, v.end, v.via)
        self.normal = None   # the first Answer works it out, next to its own changed day


class Answer:
    """Works out a question for one morning. Give it the `trips` of an earlier answer about the same
    trips and it reuses the normal day, which halves the work."""

    def __init__(self, question, roads, film_every=0, trips=None, change=None, stop=None):
        self.change = change or make_change(roads, question)
        self.trips = trips = trips or Trips(question, roads)

        def day(roads, plan):
            return OneDay(roads, trips.vehicles, trips.people, plan, film_every, stop)

        # Rust lets go of Python while it drives, so both days can run at the same time
        with ThreadPoolExecutor(2) as pool:
            changed = pool.submit(lambda: day(self.change.roads, self.change.replan(trips.plan)))
            if trips.normal is None or (film_every and trips.normal.film is None):
                trips.normal = day(roads, trips.plan)
            self.normal, self.changed = trips.normal, changed.result()

    def compare(self, what):
        return compare(getattr(self.normal, what), getattr(self.changed, what))

    def everyone(self):
        """Per person instead of per vehicle: one person in each car, plus all passengers."""
        return compare(*(np.concatenate([day.car, day.passenger]) for day in (self.normal, self.changed)))

    def numbers(self):
        stops = [sum(map(len, day.stages)) for day in (self.normal, self.changed)]
        return {
            "everyone": self.everyone(),
            **{what: self.compare(what) for what in ("car", "passenger", "wait", "matatu")},
            "used": {"normal": self.normal.raw.vehicles_on(self.change.where.tolist()),
                     "changed": self.changed.raw.vehicles_on(self.change.where.tolist())},
            "stops_missed": 1 - stops[1] / stops[0] if stops[0] else 0,
        }


class Mornings:
    """One question on several mornings, each with other random trips: the average is less a matter of luck.
    `known` holds the trips of mornings that were worked out before; new ones are added to it."""

    def __init__(self, question, roads, film_every=0, known=None):
        self.question, self.roads, self.film_every = question, roads, film_every
        self.known = {} if known is None else known
        self.change = make_change(roads, question)   # the same one every morning
        for city in (roads, self.change.roads):
            city.city, city.junctions   # built now, so two mornings at a time do not both build them
        self.done = []      # the numbers of each morning. The days themselves are too big to keep
        self.films = None   # only of the first morning

    def run(self, count, stop=None):
        """Works out the mornings that are missing, and hands over the numbers of each when it is ready.
        Raises InterruptedError soon after `stop` is set; the mornings that are done stay."""
        stop = stop or Stop()
        with ThreadPoolExecutor(TOGETHER) as pool:
            try:
                for numbers in pool.map(lambda i: self.work_out(i, stop), range(len(self.done), count)):
                    self.done.append(numbers)
                    yield numbers
            finally:
                stop.set()   # after Ctrl+C, do not finish the mornings that are still running first

    def work_out(self, i, stop):
        question = replace(self.question, seed=self.question.seed + i * APART)
        film_every = self.film_every if i == 0 else 0
        if question.trips not in self.known:
            self.known[question.trips] = Trips(question, self.roads)
        answer = Answer(question, self.roads, film_every, self.known[question.trips], self.change, stop)
        if film_every:
            self.films = {"normal": answer.normal.film, "changed": answer.changed.film}
        return answer.numbers()

    def summary(self, count=None):
        """The average of the first `count` mornings, or of all that are done."""
        done = self.done[:count]
        average = mean(done)
        clear = clear_effects(average, len(done))
        return {
            "question": asdict(self.question),
            "title": self.change.title,
            "mornings": len(done),
            **average,
            "gain": gain(average, clear),
            "each": [gain(numbers, clear or CHANCE) for numbers in done],
            "chance": chance(len(done)),
        }


def mean(values):
    """The average of numbers, or of dictionaries full of them. Leaves out what is missing (None)."""
    values = [x for x in values if x is not None]
    if not values:
        return None
    if isinstance(values[0], dict):
        return {key: mean([x[key] for x in values]) for key in values[0]}
    return sum(values) / len(values)


def chance(mornings):
    """How much the "within an hour" share of each group can change by luck alone."""
    return {group: limit / mornings ** 0.5 for group, limit in CHANCE.items()}


def clear_effects(numbers, mornings=1):
    """The groups with a change that is too big to be luck. Each is judged on its own."""
    return [group for group, limit in chance(mornings).items() if abs(more_on_time(numbers[group])) >= limit]


def more_on_time(group):
    return group["changed"]["on_time"] - group["normal"]["on_time"] if group else 0


def gain(numbers, groups):
    """How many more people of these groups arrive within an hour thanks to the change; below zero = fewer."""
    return sum(round(more_on_time(numbers[group]) * numbers[group]["count"]) for group in groups if numbers[group])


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
