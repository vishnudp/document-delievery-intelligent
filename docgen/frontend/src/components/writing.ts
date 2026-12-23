import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { LibraryDoc, Run, StageEvent, StageRun } from "../types";

/** Where one document is while it is being written. */
export interface Doing {
  state: "waiting" | "working" | "done" | "failed";
  text: string;
  /** Percent of its sections, or null when this is not known. */
  pct: number | null;
  since: string | null;
  /** The last sign of life. */
  at: string | null;
}
interface Item { id: string; label: string; state: string; detail: string }
const STARTING: Doing = { state: "waiting", text: "Starting…", pct: null, since: null, at: null };

/** From the activity of step 13: what happens with the document `${feature id}:${code}` now. */
export function doingOf(stage: StageRun | undefined, events: StageEvent[], id: string): Doing | null {
  if (!stage || stage.status === "ready" || stage.status === "stale") return STARTING;
  let item: Item | null = null, since: string | null = null, at: string | null = null;
  for (const e of events) {
    const it = (e.data as { item?: Item } | undefined)?.item;
    if (e.stage_no !== 13 || e.attempt !== stage.attempt || it?.id !== id) continue;
    item = it;
    at = e.at;
    if (it.state === "working") since ??= e.at;
  }
  if (!item) return stage.status === "running" ? STARTING : stage.status === "failed" ? { ...STARTING, state: "failed", text: stage.error ?? "The step stopped." } : null;
  const { state, detail, label } = item;
  if (state === "failed") return { state: "failed", text: detail.replace(/^\w*(Error|Failure|Failed): /, ""), pct: null, since, at };
  if (state === "done" || state === "warning") return { state: "done", text: detail, pct: 100, since, at };
  if (stage.status !== "running") return { state: "failed", text: stage.error ?? "Writing was interrupted.", pct: null, since, at };
  if (state === "queued") return { state: "waiting", text: detail ? `Waiting: ${detail.replace(/^waiting /, "")}` : "Waiting for its turn", pct: 0, since: null, at };
  const [, n, all] = /section (\d+) of (\d+)/.exec(detail) ?? [];
  // the count of tokens is not in the activity, only in the current line of the step
  const tokens = stage.progress?.message.startsWith(`${label}: `) ? /(\d+) tokens? so far/.exec(stage.progress.message)?.[1] : undefined;
  return { state: "working", pct: n ? Math.round(((Number(n) - 1) / Number(all)) * 100) : null, since, at: tokens ? stage.progress!.at : at,
    text: `${detail ? detail[0].toUpperCase() + detail.slice(1) : "Preparing"}${tokens ? `, ${tokens} tokens so far` : ""}` };
}

interface Watched { run: Run | null; events: StageEvent[]; /** master feature id -> feature id in this run */ features: Record<string, string> }

/** Follows the runs that write these documents. `doing` is null for a document that is not being written. */
export function useWriting(docs: LibraryDoc[]) {
  const [runs, setRuns] = useState<Record<string, Watched>>({});
  const runOf = useRef<Record<string, string>>({});
  const started = useRef(new Map<string, LibraryDoc>());     // what was being written since this list was opened
  const busy = docs.filter((d) => d.writing && d.master_id);
  busy.forEach((d) => started.current.set(`${d.master_id}:${d.code}`, d));
  const masters = [...new Set(busy.map((d) => d.master_id!))].sort().join(" ");

  useEffect(() => {
    if (!masters) return;
    let on = true;
    let timer = 0;
    const own: Record<string, Watched> = {};
    const look = async () => {
      for (const id of Object.keys(own)) {
        const w = own[id];
        const more = await api.runLog(id, w.events[w.events.length - 1]?.seq ?? 0);
        own[id] = { ...w, run: more.run ?? w.run, events: [...w.events, ...more.events] };
      }
      if (on || Object.keys(own).length) setRuns((r) => ({ ...r, ...own }));
    };
    (async () => {
      for (const m of masters.split(" ")) {
        try {
          const id = (await api.writePlan(m)).run_id;
          if (!id) continue;
          runOf.current[m] = id;
          own[id] ??= { run: null, events: [], features: Object.fromEntries((await api.features(id)).features.map((f) => [f.master_id, f.id])) };
        } catch { /* the list still says that it is being written */ }
      }
      const tick = async () => {
        await look().catch(() => undefined);
        if (on) timer = window.setTimeout(tick, 2000);
      };
      if (on) await tick();
    })();
    // one last look, to know how it ended
    return () => { on = false; window.clearTimeout(timer); void look().catch(() => undefined); };
  }, [masters]);

  const find = (d: LibraryDoc): Doing | null => {
    const w = runs[runOf.current[d.master_id ?? ""]];
    const f = w?.features[d.master_id ?? ""];
    return w?.run && f ? doingOf(w.run.stages.find((s) => s.stage_no === 13), w.events, `${f}:${d.code}`) : null;
  };
  const ended = [...started.current.values()].filter((d) => !docs.some((x) => x.writing && x.master_id === d.master_id && x.code === d.code));
  return {
    doing: (d: LibraryDoc) => (d.writing ? find(d) ?? STARTING : null),
    failed: ended.map((d) => ({ doc: d, why: find(d) })).filter((x) => x.why?.state === "failed").map((x) => ({ doc: x.doc, why: x.why!.text })),
    finished: ended.filter((d) => find(d)?.state === "done"),
    runOf: (d: LibraryDoc) => runOf.current[d.master_id ?? ""] ?? null,
  };
}
