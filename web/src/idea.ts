import type { Line, Question, Spot, Trips, What } from "./api";

/** What the form holds: the question, but possibly not finished yet. */
export type Idea = Trips & { mornings: number; what: What; road: string; lanes: number; start: Spot | null; end: Spot | null };

export const FIRST_IDEA: Idea = {
  what: "close", road: "Jogoo Road", lanes: 1, start: null, end: null,
  cars: 20_000, people: 10_000, smart: 50, seed: 1, mornings: 5,
};

/** The question for the simulator, without the parts that do not matter for it. Null if the idea is not finished. */
export function toQuestion({ what, road, lanes, start, end, cars, people, smart, seed, mornings }: Idea): Question | null {
  const trips = { cars, people, smart, seed, mornings };
  if (what === "close") return { what, road, lanes: 1, start: null, end: null, ...trips };
  if (what === "widen") return { what, road, lanes, start: null, end: null, ...trips };
  if (what === "lights") return { what, road: "", lanes: 1, start: null, end: null, ...trips };
  if (!start || !end || (start.lon === end.lon && start.lat === end.lat)) return null;
  return { what, road: "", lanes, start: [start.lon, start.lat], end: [end.lon, end.lat], ...trips };
}

export const sameQuestion = (a: Idea, b: Idea) => JSON.stringify(toQuestion(a)) === JSON.stringify(toQuestion(b));

/** With the same trips the normal day is the same, so answers can be compared. */
export const sameTrips = (a: Trips, b: Trips) =>
  a.cars === b.cars && a.people === b.people && a.smart === b.smart && a.seed === b.seed;

/** Kilometres in a straight line. Good enough this close to the equator. */
export const kilometres = (a: Spot, b: Spot) => Math.hypot((a.lon - b.lon) * 111.3, (a.lat - b.lat) * 110.6);

/** The map was tapped at a junction: that is the start, then the end, and after that the closest of the two moves. */
export function placeEnd(idea: Idea, spot: Spot): Idea {
  if (!idea.start) return { ...idea, start: spot };
  if (!idea.end) return { ...idea, end: spot };
  return kilometres(spot, idea.start) < kilometres(spot, idea.end) ? { ...idea, start: spot } : { ...idea, end: spot };
}

/** The line of a new road, as soon as it has two ends. */
export const newRoad = ({ start, end }: Idea): Line[] =>
  start && end ? [[[start.lon, start.lat], [end.lon, end.lat]]] : [];
