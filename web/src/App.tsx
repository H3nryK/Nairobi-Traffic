import { useEffect, useRef, useState } from "react";
import type { MapRef } from "react-map-gl/maplibre";
import { type Answer, type DayName, type Film, getAnswer, getRoadAt, getRoadLines, getRoadNames, type Line, type Question } from "./api";
import { Form } from "./Form";
import { Player } from "./Player";
import { Results } from "./Results";
import { TrafficMap, type View } from "./TrafficMap";

const NAIROBI: View = { longitude: 36.855, latitude: -1.265, zoom: 11 };
type Shown = { answer: Answer; films: Record<DayName, Film>; road: Line[] };

export function App() {
  const [question, setQuestion] = useState<Question>({ road: "Jogoo Road", cars: 20_000, people: 10_000, smart: 50, seed: 1 });
  const [roadNames, setRoadNames] = useState<string[]>([]);
  const [chosen, setChosen] = useState<Line[]>([]); // the shape of the road in the form
  const [shown, setShown] = useState<Shown | null>(null); // the last answer
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState("");
  const [view, setView] = useState(NAIROBI); // both maps always look at the same place
  const [picture, setPicture] = useState(0);
  const map = useRef<MapRef>(null);
  const report = (error: Error) => setProblem(error.message);

  useEffect(() => {
    getRoadNames().then(setRoadNames, report);
  }, []);

  const known = roadNames.includes(question.road);
  useEffect(() => {
    if (!known) return setChosen([]);
    let current = true; // false once another road is chosen before this one has loaded
    getRoadLines(question.road).then((lines) => current && setChosen(lines), report);
    return () => {
      current = false;
    };
  }, [known, question.road]);

  async function pick(lon: number, lat: number, within: number) {
    try {
      const road = await getRoadAt(lon, lat, within);
      if (road) setQuestion((q) => ({ ...q, road }));
    } catch (error) {
      report(error as Error);
    }
  }

  async function run() {
    setRunning(true);
    setProblem("");
    try {
      const [{ answer, films }, road] = await Promise.all([getAnswer(question), getRoadLines(question.road)]);
      setShown({ answer, films, road });
      setPicture(0);
    } catch (error) {
      report(error as Error);
    }
    setRunning(false);
  }

  function zoomToRoad() {
    const points = chosen.flat();
    const [lons, lats] = [points.map((p) => p[0]), points.map((p) => p[1])];
    map.current?.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 50, maxZoom: 15 });
  }

  const pictures = shown ? Math.max(shown.films.normal.counts.length, shown.films.closed.counts.length) : 0;
  const asked = shown?.answer.question.road === question.road; // the chosen road is already on the maps
  const shared = { view, onView: setView, onPick: pick, chosen: asked ? [] : chosen, road: shown?.road ?? [], picture };
  return (
    <div className="page">
      <aside>
        <h1>What if a road closes?</h1>
        <p>One Nairobi morning, simulated twice: with the road open, and with it closed.</p>
        <Form question={question} roadNames={roadNames} running={running} onChange={setQuestion} onRun={run} />
        {running && <p role="status">Moving every car, second by second. This takes about half a minute.</p>}
        {problem && <p role="alert">{problem}</p>}
        {shown && <Results answer={shown.answer} />}
      </aside>
      <main>
        <div className="maps">
          <TrafficMap title="Normal day" closed={false} film={shown?.films.normal ?? null} ref={map} {...shared} />
          <TrafficMap title={shown ? `${shown.answer.question.road} closed` : "With the road closed"} closed film={shown?.films.closed ?? null} {...shared} />
        </div>
        <div className="under">
          {shown && <Player key={shown.answer.id} pictures={pictures} every={shown.answer.every} picture={picture} onPicture={setPicture} />}
          <div className="key">
            <span><i className="flowing" />Flowing</span>
            <span><i className="slow" />Slow (under 60% of full speed)</span>
            <span><i className="jammed" />Jammed (under 30%)</span>
            <span><i className="matatu" />Matatu</span>
            <span><i className="dash" />Closed road</span>
            <button onClick={zoomToRoad} disabled={chosen.length === 0}>Zoom to {known ? question.road : "road"}</button>
            <button onClick={() => map.current?.flyTo({ center: [NAIROBI.longitude, NAIROBI.latitude], zoom: NAIROBI.zoom })}>Whole city</button>
          </div>
        </div>
      </main>
    </div>
  );
}
