import type { Ref } from "react";
import type { Answer, Comparison, Day } from "./api";

const minutes = (day: Day) => (day.minutes === null ? "–" : day.minutes.toFixed(1));
const percent = (share: number) => `${Math.round(share * 100)}%`;

export function Results({ answer, ref }: { answer: Answer; ref: Ref<HTMLElement> }) {
  const { question, matatu, wait } = answer;
  return (
    <section aria-label="Results" ref={ref}>
      <h2>{question.road}: open → closed</h2>
      <table>
        <thead>
          <tr>
            <td />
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
      <p>{answer.rerouted.toLocaleString("en")} vehicles had to find another way.</p>
      {matatu && wait && (
        <p>
          {matatu.count} matatus ran. The closure cuts off {percent(answer.stops_missed)} of their stops. The wait at the
          stage goes from {minutes(wait.normal)} to {minutes(wait.closed)} minutes.
        </p>
      )}
      <p>Averages leave out people who never arrived. “Within an hour” counts them as late, so it is the fairer number.</p>
      <p>
        Changes under {Math.round(answer.chance * 100)} points can be chance, and passengers jump around most. Shuffle the
        trips and run again to be sure.
      </p>
    </section>
  );
}

function Row({ label, group: { normal, closed } }: { label: string; group: Comparison }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <Change from={minutes(normal)} to={minutes(closed)} />
      <Change from={percent(normal.on_time)} to={percent(closed.on_time)} />
      <Change from={normal.never.toLocaleString("en")} to={closed.never.toLocaleString("en")} />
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
