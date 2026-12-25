import { type ReactNode, useEffect, useRef, useState } from "react";
import type { MapRef } from "react-map-gl/maplibre";
import { type Answer, type DayName, type Film, getAnswer, getRoadAt, getRoadLines, getRoadNames, type Line, madeLate, type Question } from "./api";
import { Asked, sameTrips } from "./Asked";
import { Drawer } from "./Drawer";
import { Form } from "./Form";
import { Player } from "./Player";
import { Results } from "./Results";
import { LOW, SHEET, useMedia } from "./theme";
import { TrafficMap, type View } from "./TrafficMap";

const NAIROBI: View = { longitude: 36.855, latitude: -1.265, zoom: 11 };
const NOTHING: Line[] = [];
type Shown = { answer: Answer; films: Record<DayName, Film>; road: Line[] };

export function App() {
  const [question, setQuestion] = useState<Question>({ road: "Jogoo Road", cars: 20_000, people: 10_000, smart: 50, seed: 1 });
  const [roadNames, setRoadNames] = useState<string[]>([]);
  const [chosen, setChosen] = useState<Line[]>([]); // the shape of the road in the form
  const [shown, setShown] = useState<Shown | null>(null); // the answer on the maps
  const [answers, setAnswers] = useState<Answer[]>([]); // every answer so far
  const [running, setRunning] = useState<Question | null>(null);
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
  }, []);

  useEffect(() => {
    let current = true; // false once another road is chosen before this one has loaded
    getRoadLines(question.road).then((lines) => current && setChosen(lines), report);
    return () => {
      current = false;
    };
  }, [question.road]);

  async function pick(lon: number, lat: number, within: number) {
    try {
      const road = await getRoadAt(lon, lat, within);
      if (road) setQuestion((q) => ({ ...q, road }));
    } catch (error) {
      report(error as Error);
    }
  }

  async function run(asked: Question) {
    setQuestion(asked);
    setRunning(asked);
    setProblem("");
    if (phone) setOpen(false); // out of the way, to watch the map
    try {
      const [{ answer, films }, road] = await Promise.all([getAnswer(asked), getRoadLines(asked.road)]);
      setShown({ answer, films, road });
      setAnswers((all) => [answer, ...all.filter((a) => a.id !== answer.id)]);
      setPicture(0);
    } catch (error) {
      report(error as Error);
    }
    setRunning(null);
  }

  function zoomToRoad() {
    const points = chosen.flat();
    const [lons, lats] = [points.map((p) => p[0]), points.map((p) => p[1])];
    map.current?.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 50, maxZoom: 15 });
  }

  const last = shown?.answer.question;
  const upToDate = !!last && last.road === question.road && sameTrips(last, question);
  // Opening the drawer on a phone when there is an answer: go straight to it
  useEffect(() => {
    if (open && phone && upToDate) results.current?.scrollIntoView();
  }, [open, phone, upToDate]);

  const runButton = (
    <button type="button" className="main" disabled={!!running || upToDate || roadNames.length === 0} onClick={() => run(question)}>
      {running ? <Stopwatch /> : upToDate ? "Up to date" : "Run"}
    </button>
  );

  let headline: ReactNode = <>Close <b>{question.road}</b>?</>;
  if (problem) headline = problem;
  else if (running) headline = <>Closing <b>{running.road}</b>…</>;
  else if (upToDate) headline = <Outcome answer={shown!.answer} />;
  else if (open) headline = <b>What if a road closes?</b>;

  const pictures = shown ? Math.max(shown.films.normal.counts.length, shown.films.closed.counts.length) : 0;
  const shared = {
    view, picture, onView: setView, onPick: pick,
    chosen: last?.road === question.road ? NOTHING : chosen, // no need to mark a road that is already drawn
    road: shown?.road ?? NOTHING,
  };
  return (
    <div className="page" data-drawer={open ? "open" : "closed"}>
      <Drawer open={open} onOpen={setOpen} sheet={sheet} headline={headline} action={!upToDate && runButton}>
        <Form question={question} roadNames={roadNames} running={!!running} onChange={setQuestion} />
        {runButton}
        {!upToDate && (
          <p className="hint" role="status">
            {last && sameTrips(last, running ?? question)
              ? "Same trips as before, so only the closed day has to be worked out: about 15 seconds."
              : "Every car and matatu moves second by second: about half a minute."}
          </p>
        )}
        {problem && <p role="alert">{problem}</p>}
        {shown && <Results answer={shown.answer} ref={results} />}
        {shown && <Asked answers={answers} shown={shown.answer} running={!!running} onAsk={run} />}
      </Drawer>
      <main>
        <div className="maps">
          <TrafficMap title="Normal day" closed={false} film={shown?.films.normal ?? null} ref={map} {...shared} />
          <TrafficMap title={last ? `${last.road} closed` : "With the road closed"} closed film={shown?.films.closed ?? null} {...shared} />
        </div>
        {shown && <Player key={shown.answer.id} pictures={pictures} every={shown.answer.every} picture={picture} onPicture={setPicture} />}
        <div className="under">
          <div className="key">
            <span><i className="flowing" />Flowing</span>
            <span><i className="slow" />Slow<small>under 60% of full speed</small></span>
            <span><i className="jammed" />Jammed<small>under 30%</small></span>
            <span><i className="matatu" />Matatu</span>
            <span><i className="dash" />Closed road</span>
          </div>
          <div className="zoom">
            <button type="button" onClick={zoomToRoad} disabled={chosen.length === 0}>Zoom to {question.road}</button>
            <button type="button" onClick={() => map.current?.flyTo({ center: [NAIROBI.longitude, NAIROBI.latitude], zoom: NAIROBI.zoom })}>Whole city</button>
          </div>
        </div>
      </main>
    </div>
  );
}

/** The answer in one line. */
function Outcome({ answer }: { answer: Answer }) {
  const late = madeLate(answer);
  return (
    <>
      <b>{answer.question.road} closed:</b>{" "}
      {late ? `${late.toLocaleString("en")} more people need over an hour` : "no clear effect on the city"}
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
