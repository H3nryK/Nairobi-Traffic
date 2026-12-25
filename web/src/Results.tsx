import type { Ref } from "react";
import type { Answer, Comparison, Day, What } from "./api";
import { signed } from "./Asked";

const minutes = (day: Day) => (day.minutes === null ? "–" : day.minutes.toFixed(1));
const percent = (share: number) => `${(share * 100).toFixed(1)}%`;
const whole = (n: number) => Math.round(n).toLocaleString("en"); // an average can be 80.4 vehicles

type Props = { answer: Answer; what: What; ref: Ref<HTMLElement> };

export function Results({ answer, what, ref }: Props) {
  const { matatu, wait, used, mornings, each, chance } = answer;
  return (
    <section aria-label="Results" ref={ref}>
      <h2>{answer.title}</h2>
      {mornings > 1 && (
        <>
          <p>The average of {mornings} mornings, each with other random trips. The maps show the first one.</p>
          <p>People within an hour, morning by morning: {each.map(signed).join(" · ")}.</p>
        </>
      )}
      <table>
        <thead>
          <tr>
            <td>Before → after</td>
            <th scope="col">Average minutes</th>
            <th scope="col">Within an hour</th>
            <th scope="col">Never arrived</th>
          </tr>
        </thead>
        <tbody>
          <Row label="Everyone" group={answer.everyone} />
          <Row label="Car drivers" group={answer.car} />
          {answer.passenger && <Row label="Matatu passengers" group={answer.passenger} />}
        </tbody>
      </table>
      <p>
        Vehicles that {what === "lights" ? "came past these lights" : "drove on this road"}: {whole(used.normal)} → {whole(used.changed)}.
      </p>
      {matatu && wait && (
        <p>
          The wait for one of the {whole(matatu.count)} matatus goes from {minutes(wait.normal)} to {minutes(wait.changed)} minutes.
          {answer.stops_missed > 0 && ` ${Math.round(answer.stops_missed * 100)}% of their stops are cut off.`}
        </p>
      )}
      <p>Averages leave out people who never arrived. “Within an hour” counts them as late, so it is the fairer number.</p>
      <p>
        Changes under {(chance.car * 100).toFixed(1)} points for drivers and {(chance.passenger * 100).toFixed(1)} for
        passengers can be luck. More mornings make that smaller.
      </p>
    </section>
  );
}

function Row({ label, group: { normal, changed } }: { label: string; group: Comparison }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <Change from={minutes(normal)} to={minutes(changed)} />
      <Change from={percent(normal.on_time)} to={percent(changed.on_time)} />
      <Change from={whole(normal.never)} to={whole(changed.never)} />
    </tr>
  );
}

function Change({ from, to }: { from: string; to: string }) {
  return (
    <td>
      {from} → <b>{to}</b>
    </td>
  );
}
