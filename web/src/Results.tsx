import type { Ref } from "react";
import type { Answer, Comparison, Day, What } from "./api";

const minutes = (day: Day) => (day.minutes === null ? "–" : day.minutes.toFixed(1));
const percent = (share: number) => `${Math.round(share * 100)}%`;

type Props = { answer: Answer; what: What; ref: Ref<HTMLElement> };

export function Results({ answer, what, ref }: Props) {
  const { matatu, wait, used } = answer;
  return (
    <section aria-label="Results" ref={ref}>
      <h2>{answer.title}</h2>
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
        Vehicles that {what === "lights" ? "came past these lights" : "drove on this road"}: {used.normal.toLocaleString("en")} → {used.changed.toLocaleString("en")}.
      </p>
      {matatu && wait && (
        <p>
          The wait for one of the {matatu.count} matatus goes from {minutes(wait.normal)} to {minutes(wait.changed)} minutes.
          {answer.stops_missed > 0 && ` ${percent(answer.stops_missed)} of their stops are cut off.`}
        </p>
      )}
      <p>Averages leave out people who never arrived. “Within an hour” counts them as late, so it is the fairer number.</p>
      <p>
        Changes under {answer.chance.car * 100} points for drivers and {answer.chance.passenger * 100} for passengers can be
        chance. Shuffle the trips and run again to be sure.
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
      <Change from={normal.never.toLocaleString("en")} to={changed.never.toLocaleString("en")} />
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
