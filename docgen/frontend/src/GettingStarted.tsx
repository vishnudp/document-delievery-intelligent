import { useEffect, useState } from "react";
import { di, type FirstSteps } from "./delivery/client";
import "./homeExtras.css";

const HIDE = "docgen.firstSteps.hidden";

/**
 * First steps, on Home: connect Jira, add people, create a project, run requirements and documentation, plan a sprint. Each is ticked from
 * what is recorded, so nothing is ticked by hand. When all are done it shrinks to one line; the person can hide it (in this browser only).
 */
export function GettingStarted() {
  const [data, setData] = useState<FirstSteps | null>(null);
  const [hidden, setHidden] = useState(() => localStorage.getItem(HIDE) === "1");
  const [open, setOpen] = useState(false);
  useEffect(() => { if (!hidden) di.firstSteps().then(setData).catch(() => setData(null)); }, [hidden]);
  if (hidden || !data) return null;
  if (data.done === data.total && !open) return (
    <p className="gs gs--done"><span className="gs__mark" aria-hidden>✓</span> <strong>First steps:</strong> all {data.total} done.{" "}
      <button type="button" className="link small" onClick={() => setOpen(true)}>Show them</button>{" · "}
      <button type="button" className="link small" onClick={() => { localStorage.setItem(HIDE, "1"); setHidden(true); }}>Hide</button></p>);
  const next = data.steps.find((s) => !s.done);
  const hide = () => { localStorage.setItem(HIDE, "1"); setHidden(true); };
  return (
    <section className="gs" aria-labelledby="gs-title">
      <div className="gs__head">
        <h2 id="gs-title">First steps <span className="muted small">{data.done} of {data.total} done</span></h2>
        <span className="gs__actions">
          {next && <a href={next.href} className="btn btn--primary small">Next: {next.title}</a>}
          {!next && <button type="button" className="link small" onClick={() => setOpen(false)}>Close</button>}
          <button type="button" className="link small" onClick={hide} title="Hide the first steps in this browser">Hide</button>
        </span>
      </div>
      <div className="gs__bar" role="progressbar" aria-valuemin={0} aria-valuemax={data.total} aria-valuenow={data.done}
        aria-label={`${data.done} of ${data.total} first steps done`}>
        <span style={{ width: `${(100 * data.done) / data.total}%` }} />
      </div>
      <ol className="gs__list">
        {data.steps.map((s, i) => (
          <li key={s.key} className={`gs__step${s.done ? " is-done" : ""}${s === next ? " is-next" : ""}`}>
            <span className="gs__mark" aria-hidden>{s.done ? "✓" : i + 1}</span>
            <span className="gs__text">
              {s.done ? <span className="gs__title">{s.title}</span> : <a href={s.href} className="gs__title">{s.title}</a>}
              <span className="muted small">{s.done ? "Done" : s.detail}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
