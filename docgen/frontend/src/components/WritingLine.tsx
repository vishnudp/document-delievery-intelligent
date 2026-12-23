import { fmtDuration, useNow } from "./ProgressPanel";
import type { Doing } from "./writing";

/** The progress of one document, under its row in a list. */
export function WritingLine({ title, next, d }: { title: string; /** The version that is being written. */ next: number; d: Doing }) {
  const live = d.state === "working";
  const now = useNow(live);
  const quiet = live && d.at ? now - new Date(d.at).getTime() : 0;
  if (d.state === "failed") return <p className="writing-line bad">Not written: {d.text}</p>;
  if (d.state === "done") return <p className="writing-line ok">The new version is written. Its diagrams and checks follow.</p>;
  return (
    <div className="writing-line">
      <p><span className="spinner" aria-hidden="true" /> <strong>Writing version {next}.</strong> {d.text}{live && d.since && <span className="muted">, for {fmtDuration(now - new Date(d.since).getTime())}</span>}</p>
      <div className={`bar ${d.pct == null ? "bar--unknown" : ""}`} role="progressbar" aria-label={`Progress of ${title}`} aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={d.pct ?? undefined} aria-valuetext={d.text}><span style={{ width: d.pct == null ? undefined : `${Math.max(d.pct, 2)}%` }} /></div>
      {quiet > 60000 && <p className="small muted">Still working. Without a graphics card, a model on your own computer can need 10 to 15 minutes for one section.</p>}
    </div>
  );
}
