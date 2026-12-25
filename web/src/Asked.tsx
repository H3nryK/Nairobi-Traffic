import type { Answer } from "./api";
import { type Idea, sameTrips } from "./idea";

export type Past = { idea: Idea; answer: Answer };
type Props = { past: Past[]; shown: Past; running: boolean; onAsk: (idea: Idea) => void };

/** Everything you tried with the same trips, best first, so you can compare. */
export function Asked({ past, shown, running, onAsk }: Props) {
  const comparable = past.filter((p) => sameTrips(p.idea, shown.idea)).sort((a, b) => a.answer.late - b.answer.late);
  if (comparable.length < 2) return null;
  return (
    <section>
      <h2>Compare your ideas</h2>
      <p>People who need over an hour, next to a normal day. Best idea first.</p>
      <ol className="asked">
        {comparable.map(({ idea, answer: { id, title, late } }) => (
          <li key={id}>
            <button type="button" disabled={running} aria-current={id === shown.answer.id} onClick={() => onAsk(idea)}>
              <span>{title}</span>
              {late ? <b>{(late > 0 ? "+" : "−") + Math.abs(late).toLocaleString("en")}</b> : <small>no clear effect</small>}
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
