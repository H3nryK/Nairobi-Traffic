import { useEffect, useState } from "react";
import type { Question } from "./api";

type Props = {
  question: Question;
  roadNames: string[];
  running: boolean;
  onChange: (question: Question) => void;
  onRun: () => void;
};

export function Form({ question, roadNames, running, onChange, onRun }: Props) {
  const known = roadNames.includes(question.road);
  const set = (part: Partial<Question>) => onChange({ ...question, ...part });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onRun();
      }}
    >
      <label>
        Road to close
        <input
          list="roads"
          value={question.road}
          onChange={(e) => set({ road: e.target.value })}
          onFocus={(e) => e.target.select()}
          placeholder="Type a name, or click the map"
          autoComplete="off"
        />
      </label>
      <datalist id="roads">
        {roadNames.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      {!known && question.road && roadNames.length > 0 && <small>Pick a road from the list, or click one on the map.</small>}
      <Slider label="Cars" value={question.cars} max={40_000} step={1000} min={1000} onChange={(cars) => set({ cars })} />
      <Slider label="Matatu passengers" value={question.people} max={20_000} step={1000} onChange={(people) => set({ people })} />
      <Slider label="Car drivers who avoid jams" value={question.smart} max={100} step={10} unit="%" onChange={(smart) => set({ smart })} />
      <div className="buttons">
        <button className="main" disabled={running || !known}>
          {running ? <Stopwatch /> : "Run"}
        </button>
        <button type="button" disabled={running} onClick={() => set({ seed: question.seed + 1 })} title="Same settings, other random trips">
          New trips (#{question.seed})
        </button>
      </div>
    </form>
  );
}

type SliderProps = { label: string; value: number; min?: number; max: number; step: number; unit?: string; onChange: (value: number) => void };

function Slider({ label, value, min = 0, max, step, unit = "", onChange }: SliderProps) {
  return (
    <label>
      <span>
        {label} <output>{value.toLocaleString("en") + unit}</output>
      </span>
      <input type="range" {...{ min, max, step, value }} onChange={(e) => onChange(+e.target.value)} />
    </label>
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
