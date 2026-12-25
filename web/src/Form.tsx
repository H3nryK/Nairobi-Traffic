import type { Spot, What } from "./api";
import { type Idea, kilometres } from "./idea";
import { RoadField } from "./RoadField";

const CHOICES: [What, string][] = [["close", "Close a road"], ["widen", "Add lanes"], ["build", "New road"], ["lights", "Fix the lights"]];

type Props = {
  idea: Idea;
  roadNames: string[];
  /** How many traffic lights do not work */
  broken: number;
  running: boolean;
  onChange: (idea: Idea) => void;
};

export function Form({ idea, roadNames, broken, running, onChange }: Props) {
  const { what, start, end } = idea;
  const set = (part: Partial<Idea>) => onChange({ ...idea, ...part });
  return (
    <div className="form">
      <fieldset className="what">
        <legend>What if…</legend>
        {CHOICES.map(([value, label]) => (
          <label key={value}>
            <input type="radio" name="what" checked={what === value} onChange={() => set({ what: value, lanes: value === "build" ? 2 : 1 })} />
            {label}
          </label>
        ))}
      </fieldset>
      {what === "build" ? (
        <div className="ends">
          <End letter="A" spot={start} empty="Tap the map where it starts" />
          <End letter="B" spot={end} empty={start ? "Now tap where it ends" : "Then tap where it ends"} />
          {(start || end) && (
            <div className="row">
              <span>{start && end ? `${kilometres(start, end).toFixed(1)} km, drag A or B to move it` : ""}</span>
              <button type="button" onClick={() => set({ start: null, end: null })}>Start over</button>
            </div>
          )}
        </div>
      ) : what === "lights" ? (
        <p>
          {broken} of the traffic lights are broken. What if they worked, and changed as soon as nobody comes through any
          more, instead of police who let one side go for minutes?
        </p>
      ) : (
        <RoadField label={what === "close" ? "Road to close" : "Road to widen"} road={idea.road} roadNames={roadNames} onRoad={(road) => set({ road })} />
      )}
      {(what === "widen" || what === "build") && (
        <Slider
          label={what === "widen" ? "Extra lanes in each direction" : "Lanes in each direction"}
          value={idea.lanes} min={1} max={4} step={1} onChange={(lanes) => set({ lanes })}
        />
      )}
      <Slider label="Cars" value={idea.cars} max={40_000} step={1000} min={1000} onChange={(cars) => set({ cars })} />
      <Slider label="Matatu passengers" value={idea.people} max={20_000} step={1000} onChange={(people) => set({ people })} />
      <Slider label="Car drivers who avoid jams" value={idea.smart} max={100} step={10} unit="%" onChange={(smart) => set({ smart })} />
      <Slider label="Mornings to average" value={idea.mornings} min={1} max={10} step={1} onChange={(mornings) => set({ mornings })} />
      <button type="button" disabled={running} onClick={() => set({ seed: idea.seed + 1 })}>
        Shuffle the trips (now #{idea.seed})
      </button>
    </div>
  );
}

function End({ letter, spot, empty }: { letter: string; spot: Spot | null; empty: string }) {
  return (
    <div className="end" data-set={!!spot}>
      <i className="pin">{letter}</i>
      {spot?.place ?? empty}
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
