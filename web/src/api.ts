// Everything the page asks Python (see python/nairobi_traffic/server.py)

export type Question = { road: string; cars: number; people: number; smart: number; seed: number };
export type Line = [longitude: number, latitude: number][];
export type DayName = "normal" | "closed";

/** One group of travellers on one day. `minutes` is null if nobody arrived. */
export type Day = { minutes: number | null; on_time: number; never: number };
export type Comparison = { count: number; normal: Day; closed: Day };

/** Cars in one picture of the film: [flowing, slow, jammed, matatus] */
export type Counts = [number, number, number, number];

export type Answer = {
  id: string;
  every: number; // seconds between two pictures
  question: Question;
  everyone: Comparison;
  car: Comparison;
  passenger: Comparison | null; // null without matatus
  wait: Comparison | null;
  matatu: Comparison | null;
  rerouted: number;
  stops_missed: number;
  chance: number; // smaller changes in `on_time` mean nothing
  films: Record<DayName, Counts[]>;
};

/** A film ready to show: the dots of picture `i` start at dot `begins[i]`. */
export type Film = { counts: Counts[]; begins: number[]; dots: Float32Array };

/** How many more people need over an hour because of the closure. 0 if it can be chance. */
export function madeLate({ everyone, chance }: Answer): number {
  const change = everyone.normal.on_time - everyone.closed.on_time;
  return change < chance ? 0 : Math.round(change * everyone.count);
}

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

export async function getRoadAt(lon: number, lat: number, within: number): Promise<string | null> {
  const place = new URLSearchParams({ lon: `${lon}`, lat: `${lat}`, within: `${within}` });
  return (await (await ask(`road-at?${place}`)).json()).road;
}

export const getRoadLines = async (name: string): Promise<Line[]> =>
  (await (await ask(`road?${new URLSearchParams({ name })}`)).json()).lines;

export async function getAnswer(question: Question): Promise<{ answer: Answer; films: Record<DayName, Film> }> {
  const reply = await ask("answer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(question),
  });
  const answer: Answer = await reply.json();
  const [normal, closed] = await Promise.all([getFilm(answer, "normal"), getFilm(answer, "closed")]);
  return { answer, films: { normal, closed } };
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
