import { useEffect, useState } from "react";
import { api } from "../api";
import type { MeetingSources } from "../types";
import { NotesPreview } from "../components/FullScreen";
import { di } from "../delivery/client";

const day = (s: string) => new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/**
 * Step 6: meetings of the project (recorded in Delivery → Meetings) as sources, for every feature of the run or for one. Their
 * requirement lines become requirements at step 9 that cite the meeting line. Mainly for requirement runs; a documentation run shows it
 * only when the project has meetings.
 */
export function MeetingSourcesPanel({ workspaceId, runId, requirements, onChanged }: { workspaceId: string; runId: string; requirements: boolean; onChanged: () => Promise<void> }) {
  const [data, setData] = useState<MeetingSources | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [feature, setFeature] = useState<string>("");          // "": every feature
  const [picked, setPicked] = useState<string[] | null>(null);   // null: as saved
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    api.meetingSources(workspaceId, runId).then((d) => { if (live) setData(d); }).catch((e) => { if (live) setError((e as Error).message); });
    return () => { live = false; };
  }, [workspaceId, runId]);
  if (!data) return error && requirements ? <div className="notice notice--warn" role="status">The meetings of the project could not be loaded: {error}</div> : null;
  if (!requirements && !data.meetings.length) return null;

  const saved = data.meetings.filter((m) => (feature ? m.feature_ids.includes(feature) : m.all_features)).map((m) => m.id);
  const chosen = picked ?? saved;
  const toggle = (id: string) => setPicked(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]);
  const changed = chosen.length !== saved.length || chosen.some((x) => !saved.includes(x));
  async function save() {
    setBusy(true); setError(null); setNote(null);
    try {
      const r = await api.setMeetingSources(workspaceId, runId, chosen, feature || null);
      setData(r); setPicked(null);
      setNote(`Saved: ${r.added} added, ${r.removed} removed.${r.added ? " Confirm the sources to read them at step 8." : ""}`);
      await onChanged();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <section className="block">
      <h2>Meetings</h2>
      <p className="muted small">Meetings recorded for this project (discovery, requirement workshops, refinement). The requirement lines of a chosen meeting become
        requirements at step 9 that cite the meeting line; its open questions are listed with them.</p>
      {!data.meetings.length ? <p className="muted small">No meetings yet. Record them in Requirement Intelligence → <a href={`#ws-${workspaceId}/requirements/meetings`}>Meetings</a>.</p> : <>
        {!data.editable && <p className="notice small">The meetings can be chosen only while this step waits for review: run it, or open it again, to change them.</p>}
        <label className="field" style={{ maxWidth: "28rem" }}><span>Use the chosen meetings for</span>
          <select value={feature} onChange={(e) => { setFeature(e.target.value); setPicked(null); }} disabled={!data.editable || busy}>
            <option value="">Every feature of the run</option>
            {data.features.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
          </select>
        </label>
        <ul className="plain-list">
          {data.meetings.map((m) => (
            <li key={m.id} style={{ overflowWrap: "anywhere", padding: "0.25rem 0" }}>
              <label style={{ display: "flex", gap: "0.5rem", alignItems: "baseline" }}>
                <input type="checkbox" checked={chosen.includes(m.id)} disabled={!data.editable || busy} onChange={() => toggle(m.id)} />
                <span><strong>{m.title}</strong> <span className="muted small">{day(m.held_on)} · {m.kind} · {m.requirements} requirement {m.requirements === 1 ? "line" : "lines"}, {m.questions} {m.questions === 1 ? "question" : "questions"}
                  {!feature && !m.all_features && m.feature_ids.length ? ` · chosen for ${m.feature_ids.length} ${m.feature_ids.length === 1 ? "feature" : "features"}` : ""}</span></span>
              </label>
              <span className="small"><NotesPreview title={m.title} load={async () => (await di.meeting(workspaceId, m.id)).notes ?? ""} /></span>
            </li>
          ))}
        </ul>
        <button type="button" className="primary" disabled={!data.editable || busy || !changed} onClick={() => void save()}>{busy ? "Saving…" : "Save the meetings"}</button>
      </>}
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {note && <div className="notice notice--ok" role="status">{note}</div>}
    </section>
  );
}
