import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Run, StageEvent } from "./types";

/**
 * Live view of a run over Server-Sent Events.
 * `run` arrives whenever a step's status or progress changes; `events` is the activity log.
 * The browser reconnects by itself and resumes from the last event id. Without EventSource it polls.
 */
export function useRunStream(runId: string | null) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<StageEvent[]>([]);
  const [live, setLive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRun(null);
    setEvents([]);
    setLive(false);
    if (!runId) return;

    let source: EventSource | null = null;
    let timer: number | null = null;

    const poll = async () => {
      try {
        setRun(await api.run(runId));
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      }
      timer = window.setTimeout(poll, 2000);
    };

    if (typeof EventSource === "undefined") {
      poll();
    } else {
      source = new EventSource(api.eventsUrl(runId));
      source.addEventListener("run", (m) => {
        setRun(JSON.parse((m as MessageEvent).data));
        setLive(true);
        setError(null);
      });
      source.addEventListener("stage_event", (m) => {
        const ev: StageEvent = JSON.parse((m as MessageEvent).data);
        setEvents((prev) => (prev.length && prev[prev.length - 1].seq >= ev.seq ? prev : [...prev, ev].slice(-3000)));
      });
      source.onerror = () => setLive(false);
    }
    return () => {
      source?.close();
      if (timer) window.clearTimeout(timer);
    };
  }, [runId]);

  const reload = useCallback(async () => {
    if (runId) setRun(await api.run(runId));
  }, [runId]);

  return { run, events, live, error, reload };
}
