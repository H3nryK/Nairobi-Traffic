// Everything the page asks Python (see python/nairobi_traffic/server.py)

export type What = "close" | "widen" | "build" | "lights";
export type Point = [longitude: number, latitude: number];
export type Line = Point[];
export type DayName = "normal" | "changed";

export type Trips = { cars: number; people: number; smart: number; seed: number };
/** `mornings`: how many to take the average of */
export type Question = Trips & { mornings: number; what: What; road: string; lanes: number; start: Point | null; end: Point | null };

/** A junction where a new road can start or end. `place` says where it is: "Juja Road" or "near Juja Road". */
export type Spot = { lon: number; lat: number; place: string };

/** A traffic light. "police": it is broken and officers do its work; "off": broken, and everyone just drives. */
export type Light = { name: string; lon: number; lat: number; state: "works" | "police" | "off" };

/** One group of travellers on one day. `minutes` is null if nobody arrived. */
export type Day = { minutes: number | null; on_time: number; never: number };
export type Comparison = { count: number; normal: Day; changed: Day };

/** Cars in one picture of the film: [flowing, slow, jammed, matatus] */
export type Counts = [number, number, number, number];

export type Answer = {
  id: string;
  every: number; // seconds between two pictures
  title: string; // what changed, such as "Jogoo Road closed"
  mornings: number; // how many are done; every number below is their average
  lines: Line[]; // the road it is about; for lights, the roads that lead to them
  everyone: Comparison;
  car: Comparison;
  passenger: Comparison | null; // null without matatus
  wait: Comparison | null;
  matatu: Comparison | null;
  gain: number; // how many more people arrive within an hour; below zero = fewer; 0 = can be luck
  each: number[]; // the same for every single morning
  chance: { car: number; passenger: number }; // smaller changes in `on_time` mean nothing
  used: { normal: number; changed: number }; // vehicles that drove on those roads
  stops_missed: number;
  films: Record<DayName, Counts[]>; // of the first morning
};

/** A film ready to show: the dots of picture `i` start at dot `begins[i]`. */
export type Film = { counts: Counts[]; begins: number[]; dots: Float32Array };

async function ask(path: string, options?: RequestInit): Promise<Response> {
  let reply: Response;
  try {
    reply = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("The simulator does not answer. Is `nairobi serve` still running?");
  }
  if (!reply.ok) {
    const problem = await reply.json().catch(() => null);
    throw new Error(typeof problem?.detail === "string" ? problem.detail : `The simulator failed (error ${reply.status}).`);
  }
  return reply;
}

export const getRoadNames = async (): Promise<string[]> => (await ask("roads")).json();

export const getLights = async (): Promise<Light[]> => (await ask("lights")).json();

const near = (lon: number, lat: number, within: number) => new URLSearchParams({ lon: `${lon}`, lat: `${lat}`, within: `${within}` });

export const getRoadAt = async (lon: number, lat: number, within: number): Promise<string | null> =>
  (await (await ask(`road-at?${near(lon, lat, within)}`)).json()).road;

export const getJunctionAt = async (lon: number, lat: number, within: number): Promise<Spot | null> =>
  (await ask(`junction-at?${near(lon, lat, within)}`)).json();

export const getRoadLines = async (name: string): Promise<Line[]> =>
  (await (await ask(`road?${new URLSearchParams({ name })}`)).json()).lines;

/** The average so far. `have`: how many mornings you have already. Ask again until `answer.mornings` is enough. */
export async function getAnswer(question: Question, have: number, signal: AbortSignal): Promise<Answer> {
  const reply = await ask("answer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...question, have }),
    signal,
  });
  return reply.json();
}

export async function getFilms(answer: Answer): Promise<Record<DayName, Film>> {
  const [normal, changed] = await Promise.all([getFilm(answer, "normal"), getFilm(answer, "changed")]);
  return { normal, changed };
}

async function getFilm(answer: Answer, day: DayName): Promise<Film> {
  const reply = await ask(`film?${new URLSearchParams({ id: answer.id, day })}`);
  const counts = answer.films[day];
  const begins = [0];
  for (const [flowing, slow, jammed, matatus] of counts) {
    begins.push(begins.at(-1)! + flowing + slow + jammed + matatus);
  }
  return { counts, begins, dots: new Float32Array(await reply.arrayBuffer()) };
}
