import type { Answer, Question } from "./api";

type Props = { answers: Answer[]; shown: Answer; running: boolean; onAsk: (question: Question) => void };

export const sameTrips = (a: Question, b: Question) =>
  a.cars === b.cars && a.people === b.people && a.smart === b.smart && a.seed === b.seed;

/** Roads you closed before with the same trips, worst first, so you can compare them. */
export function Asked({ answers, shown, running, onAsk }: Props) {
  const lost = (answer: Answer) => answer.everyone.normal.on_time - answer.everyone.closed.on_time;
  const comparable = answers.filter((a) => sameTrips(a.question, shown.question)).sort((a, b) => lost(b) - lost(a));
  if (comparable.length < 2) return null;
  return (
    <section>
      <h2>Which road hurts most?</h2>
      <p>People who no longer make it within an hour.</p>
      <ol className="asked">
        {comparable.map((answer) => (
          <li key={answer.id}>
            <button type="button" disabled={running} aria-current={answer.id === shown.id} onClick={() => onAsk(answer.question)}>
              <span>{answer.question.road}</span>
              <b>{Math.max(0, Math.round(lost(answer) * answer.everyone.count)).toLocaleString("en")}</b>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
