import type { Question } from "./api";
import { RoadField } from "./RoadField";

type Props = {
  question: Question;
  roadNames: string[];
  running: boolean;
  onChange: (question: Question) => void;
};

export function Form({ question, roadNames, running, onChange }: Props) {
  const set = (part: Partial<Question>) => onChange({ ...question, ...part });
  return (
    <div className="form">
      <RoadField road={question.road} roadNames={roadNames} onRoad={(road) => set({ road })} />
      <Slider label="Cars" value={question.cars} max={40_000} step={1000} min={1000} onChange={(cars) => set({ cars })} />
      <Slider label="Matatu passengers" value={question.people} max={20_000} step={1000} onChange={(people) => set({ people })} />
      <Slider label="Car drivers who avoid jams" value={question.smart} max={100} step={10} unit="%" onChange={(smart) => set({ smart })} />
      <button type="button" disabled={running} onClick={() => set({ seed: question.seed + 1 })}>
        Shuffle the trips (now #{question.seed})
      </button>
    </div>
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
