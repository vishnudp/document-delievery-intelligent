import { useEffect, useMemo, useRef, useState } from "react";
import type { StageEvent, StageRun } from "../types";

const GLYPH = { info: "·", success: "✓", warning: "!", error: "×" } as const;

export function fmtDuration(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  const m = Math.floor(s / 60);
  return m ? `${m}:${String(s % 60).padStart(2, "0")}` : `${s} s`;
}

export function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active]);
  return now;
}

interface Props {
  stage: StageRun | undefined;
  events: StageEvent[];
  /** Start with the log open (useful while running). */
  openLog?: boolean;
}

/** Live progress for one step: bar, current activity, elapsed time and the activity log of the latest attempt. */
export function ProgressPanel({ stage, events, openLog }: Props) {
  const running = stage?.status === "running";
  const now = useNow(running);
  const mine = useMemo(
    () => events.filter((e) => e.stage_no === stage?.stage_no && e.attempt === stage?.attempt),
    [events, stage?.stage_no, stage?.attempt],
  );
  const items = useMemo(() => {
    const m = new Map<string, ItemState>();
    for (const e of mine) {
      const it = (e.data as { item?: ItemState }).item;
      if (it) m.set(it.id, it);
    }
    return [...m.values()];
  }, [mine]);
  const listRef = useRef<HTMLOListElement>(null);
  const [tell, setTell] = useState(false);
  const was = useRef(stage?.status);
  useEffect(() => {      // the step ended while somebody asked to be told: a browser notice, and a mark in the tab title until they look
    const before = was.current;
    was.current = stage?.status;
    if (!tell || before !== "running" || !stage || stage.status === "running") return;
    const how = stage.status === "completed" ? "finished" : stage.status === "awaiting_review" ? "is waiting for you" : "stopped";
    const text = `Step ${stage.stage_no} ${how}.`;
    if ("Notification" in window && Notification.permission === "granted") new Notification("Docgen", { body: text });
    const title = document.title;
    document.title = `✓ ${title}`;
    const back = () => { document.title = title; window.removeEventListener("focus", back); };
    if (document.hasFocus()) window.setTimeout(back, 8000); else window.addEventListener("focus", back);
    setTell(false);
  }, [stage?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  const askToTell = () => {
    setTell(true);
    if ("Notification" in window && Notification.permission === "default") void Notification.requestPermission();
  };
  useEffect(() => {
    const el = listRef.current;
    if (el && running) el.scrollTop = el.scrollHeight; // follow the newest line while running
  }, [mine.length, running]);
  if (!stage || !stage.started_at) return null;

  const started = new Date(stage.started_at).getTime();
  const ended = stage.completed_at ? new Date(stage.completed_at).getTime()
    : !running && stage.progress?.at ? new Date(stage.progress.at).getTime() : now;   // interrupted: until its last sign of life
  const pct = stage.progress?.pct ?? null;
  const shown = stage.status === "completed" ? 100 : pct;
  const message = running ? stage.progress?.message
    : stage.status === "completed" ? "Finished"
    : stage.status === "awaiting_review" ? (stage.progress?.message ?? "Waiting for you")
    : stage.status === "stale" ? "Out of date: an earlier step changed"
    : stage.error ?? "Stopped";
  const quietFor = running && stage.progress?.at ? now - new Date(stage.progress.at).getTime() : 0;
  // time left, from the time so far and the share done; only once there is enough to go on
  const left = running && pct != null && pct >= 5 && pct < 100 && ended - started > 15000 ? ((ended - started) * (100 - pct)) / pct : null;

  return (
    <section className={`progress progress--${stage.status}`} aria-label="Progress">
      <div className="progress__head">
        <p className="progress__msg" aria-live="polite">
          {running && <span className="spinner" aria-hidden="true" />}
          {message}
        </p>
        <p className="progress__time">
          {running ? "Running for " : "Ran for "}{fmtDuration(ended - started)}
          {shown != null && running && <>, {Math.round(shown)}% done</>}
          {left != null && <>, about {left < 60000 ? "1 min" : `${Math.round(left / 60000)} min`} left</>}
        </p>
      </div>
      <div className={`bar ${shown == null ? "bar--unknown" : ""}`} role="progressbar"
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={shown ?? undefined}
        aria-valuetext={shown == null ? "Working" : `${Math.round(shown)} percent`}>
        <span style={{ width: shown == null ? undefined : `${shown}%` }} />
      </div>
      {running && (
        <p className="progress__tell">
          {tell ? <>We will tell you when it is done (a notice from the browser, and ✓ in the tab title). You can open other pages meanwhile.{" "}
            <button type="button" className="link small" onClick={() => setTell(false)}>Don't tell me</button></>
            : <>You do not need to watch this page.{" "}<button type="button" className="link small" onClick={askToTell}>Tell me when it's done</button></>}
        </p>
      )}
      {running && quietFor > 20000 && (
        <p className="progress__hint">
          Still working. Nothing new for {fmtDuration(quietFor)}; a local model loading into memory can take this long.
        </p>
      )}
      {items.length > 0 && <ItemBoard items={running ? items : items.map((i) => (i.state === "working" ? { ...i, state: "stopped" } : i))} open={running || stage.status === "failed"} />}
      {mine.length > 0 && (
        <details className="log" open={openLog ?? running}>
          <summary>Activity log ({mine.length})</summary>
          <ol ref={listRef}>
            {mine.map((e) => (
              <li key={e.seq} className={`log__row log__row--${e.level}`}>
                <span className="log__t">+{((new Date(e.at).getTime() - started) / 1000).toFixed(1)}s</span>
                <span className="log__g" aria-label={e.level}>{GLYPH[e.level]}</span>
                <span className="log__m">{e.message}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}

type State = "queued" | "working" | "stopped" | "done" | "warning" | "failed";
interface ItemState { id: string; label: string; state: State; detail: string; group?: { id: string; label: string } }
interface FeatureRow { id: string; label: string; own?: ItemState; items: ItemState[] }

const ITEM_TEXT: Record<State, string> = { queued: "Waiting", working: "Working", stopped: "Stopped", done: "Done", warning: "Needs attention", failed: "Failed" };
const over = (i: ItemState) => ["done", "warning", "failed"].includes(i.state);

/** Where a feature is, from its own state or from those of its documents, repositories or files. */
function stateOf(r: FeatureRow): State {
  if (r.own) return r.own.state;
  const has = (s: State) => r.items.some((i) => i.state === s);
  if (has("working")) return "working";
  if (has("stopped")) return "stopped";
  if (!r.items.every(over)) return "queued";
  return has("failed") ? "failed" : has("warning") ? "warning" : "done";
}

/** One row for each feature, with its documents, repositories or files inside. Answers "where is each one?". */
function ItemBoard({ items, open }: { items: ItemState[]; open: boolean }) {
  const rows = new Map<string, FeatureRow>();
  for (const i of items) {
    const { id, label } = i.group ?? i;
    const row = rows.get(id) ?? { id, label, items: [] };
    if (i.group) row.items.push(i); else row.own = i;
    rows.set(id, row);
  }
  const list = [...rows.values()];
  const states = list.map(stateOf);
  const n = (s: State) => states.filter((x) => x === s).length;
  const grouped = items.some((i) => i.group);
  return (
    <details className="board" open={open}>
      <summary>
        {n("done") + n("warning") + n("failed")} of {list.length}{grouped ? ` feature${list.length === 1 ? "" : "s"}` : ""} done
        {n("working") > 0 && <>, {n("working")} in progress</>}
        {n("stopped") > 0 && <>, {n("stopped")} stopped</>}
        {n("warning") > 0 && <>, {n("warning")} need attention</>}
        {n("failed") > 0 && <>, {n("failed")} failed</>}
      </summary>
      <ul>
        {list.map((r, k) => (
          <li key={r.id}>{r.items.length ? <Feature row={r} state={states[k]} /> : <Row i={r.own!} />}</li>
        ))}
      </ul>
    </details>
  );
}

function Mark({ state }: { state: State }) {
  return <span className="board__state">{state === "working" ? <span className="spinner" aria-hidden="true" /> : null}{ITEM_TEXT[state]}</span>;
}

function Row({ i }: { i: ItemState }) {
  return (
    <div className={`board__row board__row--${i.state}`}>
      <Mark state={i.state} /><span className="board__label">{i.label}</span><span className="board__detail">{i.detail}</span>
    </div>
  );
}

function Feature({ row, state }: { row: FeatureRow; state: State }) {
  const done = row.items.filter(over).length;
  const current = row.items.find((i) => i.state === "working") ?? row.items.find((i) => i.state === "queued" && i.detail);
  const short = (i: ItemState) => (i.label.startsWith(`${row.label} / `) ? i.label.slice(row.label.length + 3) : i.label);
  return (
    <details className="board__feature">
      <summary className={`board__row board__row--${state}`}>
        <Mark state={state} />
        <span className="board__label">{row.label}</span>
        <span className="board__detail">
          <progress max={row.items.length} value={done} aria-label={`${row.label}: ${done} of ${row.items.length} done`} /> {done} of {row.items.length}
          {current ? `. ${short(current)}${current.detail ? `: ${current.detail}` : ""}` : row.own?.detail ? `. ${row.own.detail}` : ""}
        </span>
      </summary>
      <ul>{row.items.map((i) => <li key={i.id}><Row i={{ ...i, label: short(i) }} /></li>)}</ul>
    </details>
  );
}
