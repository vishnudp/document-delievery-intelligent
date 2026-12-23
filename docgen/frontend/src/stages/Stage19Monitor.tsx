import { useState } from "react";
import { api } from "../api";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import type { ChangeEvent } from "../types";

const VERDICT = { relevant: "Affects documents", missing: "Source missing", not_relevant: "No effect", decision: "Needs a decision" };
const KIND = { jira: "Jira", confluence: "Confluence", code: "Code", postman: "Postman", branch: "Branch" } as Record<string, string>;

export function Stage19Monitor(props: StepProps) {
  const st = props.stage?.status;
  const { data, reload } = useLoad(() => api.changes(props.runId), [props.runId, st, props.stage?.attempt], st !== "running");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const events = data?.events ?? [];
  const open = events.filter((e) => e.status === "open" && (e.verdict === "relevant" || e.verdict === "missing"));
  const quiet = events.filter((e) => !open.includes(e));
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setMsg(null);
    try { await fn(); await reload(); setSel(new Set()); } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <StageShell {...props} confirmLabel="Mark these results as reviewed">
      <p className="small">A change counts only if it touches evidence the documents used: a cited section of a page or issue,
        or an analysed code file. Affected documents are marked out of date; what is published stays as it is.
        {data && (data.schedule_minutes ? ` Checked automatically every ${data.schedule_minutes} minutes.` : " Automatic checks are off. Switch them on in the project settings.")}</p>
      {data?.mock && (
        <p className="small"><button type="button" className="link" disabled={busy} onClick={() => act(async () => {
          const r = await api.mockSimulateChange(); setMsg(`Simulated: ${r.changed.join("; ")}. Run the check again.`);
        })}>Simulate a source change (mock only)</button></p>
      )}
      {msg && <div className="notice small">{msg}</div>}
      {open.length > 0 && (
        <section className="block">
          <h2>Changes that affect documents ({open.length})</h2>
          <ul className="cards">{open.map((e) => <EventCard key={e.id} e={e} checked={sel.has(e.id)} onToggle={() => toggle(e.id)} />)}</ul>
          <div className="bulk">
            <span className="small">{sel.size} selected</span>
            <button type="button" className="primary" disabled={busy || sel.size === 0} onClick={() => act(async () => {
              const r = await api.updateRun(props.runId, [...sel]);
              setMsg(`Update run started for ${r.features.join(", ")}.`);
              await props.onRunCreated?.();
            })}>Start an update run</button>
            <input aria-label="Reason for dismissing" placeholder="Reason, to dismiss instead" value={reason} onChange={(e) => setReason(e.target.value)} />
            <button type="button" className="secondary" disabled={busy || sel.size === 0 || reason.trim().length < 5}
              onClick={() => act(() => api.dismissChanges(props.runId, [...sel], reason.trim()))}>Dismiss</button>
          </div>
        </section>
      )}
      {st && st !== "running" && st !== "ready" && open.length === 0 && <p className="ok">No open change affects the documents.</p>}
      {quiet.length > 0 && (
        <details className="block"><summary>Other changes ({quiet.length})</summary>
          <ul className="cards">{quiet.map((e) => <EventCard key={e.id} e={e} />)}</ul></details>
      )}
    </StageShell>
  );
}

function EventCard({ e, checked, onToggle }: { e: ChangeEvent; checked?: boolean; onToggle?: () => void }) {
  return (
    <li className={`card card--ev-${e.verdict}`}>
      <div className="card__head">
        <label className="check card__title">
          {onToggle && <input type="checkbox" checked={checked} onChange={onToggle} />}
          <span>{e.feature}: {KIND[e.source_kind] ?? e.source_kind}, {e.title}</span>
        </label>
        <span className={`status ev--${e.verdict}`}>{VERDICT[e.verdict]}{e.status !== "open" ? `, ${e.status}` : ""}</span>
      </div>
      <p className="small">{e.detail}</p>
      {e.affected_docs.length > 0 && <p className="small">Affects: {e.affected_docs.map((d) => `${d.code} (${d.reason})`).join("; ")}</p>}
      <p className="muted small">Found {new Date(e.detected_at).toLocaleString()}</p>
    </li>
  );
}
