import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import type { MapRef } from "react-map-gl/maplibre";
import { type Answer, type DayName, type Film, getAnswer, getFilms, getJunctionAt, getLights, getRoadAt, getRoadLines, getRoadNames, type Light, type Line, type Point } from "./api";
import { Asked, type Past } from "./Asked";
import { Drawer } from "./Drawer";
import { Form } from "./Form";
import { FIRST_IDEA, type Idea, kilometres, newRoad, placeEnd, sameQuestion, toQuestion } from "./idea";
import { Player } from "./Player";
import { Results } from "./Results";
import { LOW, SHEET, useMedia } from "./theme";
import { LightIcon, TrafficMap, type View } from "./TrafficMap";

const NAIROBI: View = { longitude: 36.855, latitude: -1.265, zoom: 11 };
const NOTHING: Line[] = [];
type Shown = Past & { films: Record<DayName, Film> };

export function App() {
  const [idea, setIdea] = useState(FIRST_IDEA); // what is in the form
  const [roadNames, setRoadNames] = useState<string[]>([]);
  const [lights, setLights] = useState<Light[]>([]);
  const fixed = useMemo(() => lights.map((light): Light => ({ ...light, state: "works" })), [lights]);
  const [roadLines, setRoadLines] = useState<Line[]>([]); // the shape of idea.road
  const [shown, setShown] = useState<Shown | null>(null); // the answer on the maps
  const [past, setPast] = useState<Past[]>([]); // every answer so far
  const [running, setRunning] = useState<Idea | null>(null); // no answer yet, not even of one morning
  const [adding, setAdding] = useState(false); // there is an answer, and more mornings are on their way
  const latest = useRef<AbortController>(null); // a new run ends the one before
  const [problem, setProblem] = useState("");
  const [view, setView] = useState(NAIROBI); // both maps always look at the same place
  const [picture, setPicture] = useState(0);
  const map = useRef<MapRef>(null);
  const report = (error: Error) => setProblem(error.message);

  // On a phone the drawer starts closed, so you see the map first
  const sheet = useMedia(SHEET);
  const low = useMedia(LOW);
  const phone = sheet || low;
  const [open, setOpen] = useState(!phone);
  useEffect(() => setOpen(!phone), [phone]);
  const results = useRef<HTMLElement>(null);

  useEffect(() => {
    getRoadNames().then(setRoadNames, report);
    getLights().then(setLights, report);
  }, []);

  useEffect(() => {
    let current = true; // false once another road is chosen before this one has loaded
    getRoadLines(idea.road).then((lines) => current && setRoadLines(lines), report);
    return () => {
      current = false;
    };
  }, [idea.road]);

  function change(next: Idea) {
    setProblem("");
    setIdea(next);
    if (phone && next.what === "build" && idea.what !== "build" && !toQuestion(next)) setOpen(false); // the map is next
  }

  /** The map was tapped: that chooses a road, or an end of a new one. */
  async function pick(lon: number, lat: number, within: number) {
    if (idea.what === "build") return place(lon, lat, within, placeEnd);
    if (idea.what === "lights") return; // there is nothing to choose
    try {
      const road = await getRoadAt(lon, lat, within);
      if (road) change({ ...idea, road });
    } catch (error) {
      report(error as Error);
    }
  }

  async function place(lon: number, lat: number, within: number, put: typeof placeEnd) {
    try {
      const spot = await getJunctionAt(lon, lat, Math.max(within, 200));
      setProblem(spot ? "" : "There is no street near that spot.");
      if (spot) setIdea((now) => put(now, spot));
    } catch (error) {
      report(error as Error);
    }
  }

  async function run(asked: Idea) {
    const question = toQuestion(asked);
    if (!question) return;
    latest.current?.abort();
    latest.current = new AbortController();
    const { signal } = latest.current;
    setIdea(asked);
    setRunning(asked);
    setAdding(false);
    setProblem("");
    if (phone) setOpen(false); // out of the way, to watch the map
    try {
      let films: Record<DayName, Film> | null = null;
      for (let done = 0; done < asked.mornings; ) {
        const answer = await getAnswer(question, done, signal);
        const first = !films;
        films ??= await getFilms(answer);
        if (signal.aborted) return;
        if (first) setPicture(0);
        setRunning(null);
        done = answer.mornings;
        setAdding(done < asked.mornings);
        setShown({ idea: asked, answer, films });
        setPast((all) => [{ idea: asked, answer }, ...all.filter((p) => p.answer.id !== answer.id)]);
      }
    } catch (error) {
      if (signal.aborted) return;
      report(error as Error);
      setRunning(null);
      setAdding(false);
    }
  }

  const building = idea.what === "build";
  const fixing = idea.what === "lights";
  const broken = lights.filter((light) => light.state !== "works");
  const chosen = building ? newRoad(idea) : fixing ? NOTHING : roadLines;
  const points: Point[] = fixing ? broken.map(({ lon, lat }) => [lon, lat]) : chosen.flat();
  function zoomThere() {
    const [lons, lats] = [points.map((p) => p[0]), points.map((p) => p[1])];
    map.current?.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 50, maxZoom: 15 });
  }

  const upToDate = !!shown && sameQuestion(shown.idea, idea) && !!toQuestion(idea);
  // Opening the drawer on a phone when there is an answer: go straight to it
  useEffect(() => {
    if (open && phone && upToDate) results.current?.scrollIntoView();
  }, [open, phone, upToDate]);

  const ready = roadNames.length > 0 && !!toQuestion(idea);
  const runButton = (
    <button type="button" className="main" disabled={!!running || upToDate || !ready} onClick={() => run(idea)}>
      {running ? <Stopwatch /> : upToDate ? "Up to date" : "Run"}
    </button>
  );

  let headline: ReactNode = <Asking idea={idea} />;
  if (problem) headline = problem;
  else if (running) headline = "Working it out, second by second…";
  else if (upToDate) headline = <Outcome answer={shown.answer} of={adding ? idea.mornings : 0} />;
  else if (open) headline = <b>What if Nairobi changed something?</b>;

  const pictures = shown ? Math.max(shown.films.normal.counts.length, shown.films.changed.counts.length) : 0;
  const what = shown?.idea.what ?? idea.what; // what the lines on the maps mean
  const shared = {
    view, picture, onView: setView, onPick: pick,
    start: building ? idea.start : null,
    end: building ? idea.end : null,
    onDrag: (end: "start" | "end", lon: number, lat: number, within: number) =>
      place(lon, lat, within, (now, spot) => ({ ...now, [end]: spot })),
    chosen: upToDate ? NOTHING : chosen, // no need to mark a road that is already drawn
    road: what === "lights" ? NOTHING : (shown?.answer.lines ?? NOTHING), // fixed lights show it themselves
  };
  return (
    <div className="page" data-drawer={open ? "open" : "closed"}>
      <Drawer open={open} onOpen={setOpen} sheet={sheet} headline={headline} action={(running || (ready && !upToDate)) && runButton}>
        <Form idea={idea} roadNames={roadNames} broken={broken.length} running={!!running} onChange={change} />
        {runButton}
        <p className="hint" role="status">
          {upToDate
            ? adding && `${shown.answer.mornings} of ${idea.mornings} mornings done. The average gets better with each one.`
            : `Every car and matatu moves second by second. The first morning takes about 20 seconds${idea.mornings > 1 ? ", then the others follow" : ""}.`}
        </p>
        {problem && <p role="alert">{problem}</p>}
        {shown && <Results answer={shown.answer} what={what} ref={results} />}
        {shown && <Asked past={past} shown={shown} running={!!running} onAsk={run} />}
      </Drawer>
      <main>
        <div className="maps">
          <TrafficMap title="Normal day" lights={lights} look={what === "build" ? "dashed" : "solid"} film={shown?.films.normal ?? null} ref={map} {...shared} />
          <TrafficMap
            title={!shown ? "After the change" : what === "build" ? "With the new road" : shown.answer.title}
            lights={what === "lights" ? fixed : lights}
            look={({ close: "dashed", widen: "wide", build: "solid", lights: "solid" } as const)[what]}
            film={shown?.films.changed ?? null}
            {...shared}
          />
        </div>
        {shown && <Player key={shown.answer.id} pictures={pictures} every={shown.answer.every} picture={picture} onPicture={setPicture} />}
        <div className="under">
          <div className="key">
            <span><i className="flowing" />Flowing</span>
            <span><i className="slow" />Slow<small>under 60% of full speed</small></span>
            <span><i className="jammed" />Jammed<small>under 30%</small></span>
            <span><i className="matatu" />Matatu</span>
            <span><LightIcon state="works" />Traffic light</span>
            <span><LightIcon state="police" />Broken light<small>police direct the cars</small></span>
            {what === "widen" && <span><i className="wide" />Wider road</span>}
            {what === "close" && <span><i className="dash" />Closed road</span>}
            {what === "build" && <span><i className="dash" />Not built yet</span>}
          </div>
          <div className="zoom">
            <button type="button" onClick={zoomThere} disabled={points.length === 0}>
              Zoom to {building ? "the new road" : fixing ? "the broken lights" : idea.road}
            </button>
            <button type="button" onClick={() => map.current?.flyTo({ center: [NAIROBI.longitude, NAIROBI.latitude], zoom: NAIROBI.zoom })}>Whole city</button>
          </div>
        </div>
      </main>
    </div>
  );
}

/** The question in one line, or what is still missing. */
function Asking({ idea: { what, road, lanes, start, end } }: { idea: Idea }) {
  if (what === "close") return <>Close <b>{road}</b>?</>;
  if (what === "widen") return <>Add {lanes} {lanes > 1 ? "lanes" : "lane"} to <b>{road}</b>?</>;
  if (what === "lights") return <>Fix all <b>broken traffic lights</b>?</>;
  if (!start) return "Tap the map where the new road starts";
  if (!end) return "Now tap where it ends";
  return <>Build <b>{kilometres(start, end).toFixed(1)} km</b> of road, {start.place} to {end.place}?</>;
}

/** The answer in one line. `of`: how many mornings it will be about, while they are not all done. */
function Outcome({ answer: { title, gain, mornings }, of }: { answer: Answer; of: number }) {
  return (
    <>
      <b>{gain ? `${Math.abs(gain).toLocaleString("en")} ${gain > 0 ? "more" : "fewer"} people arrive within an hour` : "No clear effect"}:</b>{" "}
      {title}
      {of > 0 && <small> ({mornings} of {of} mornings)</small>}
    </>
  );
}

function Stopwatch() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return <>Running… {seconds} s</>;
}
