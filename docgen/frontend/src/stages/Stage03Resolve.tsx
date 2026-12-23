import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { IssuePicker } from "../components/IssuePicker";
import { FeatureFiles, ReadFrom, ReadFromAll, toolsOf } from "../components/ReadFrom";
import { StageShell, type StepProps } from "../components/StageShell";
import type { Feature } from "../types";
import { useAction, useFeatures } from "./useFeatures";

const RES_TEXT: Record<Feature["resolution"], string> = {
  resolved: "Found in Jira", manual: "Kept by name", ambiguous: "Choose a match", unmatched: "Not found",
  excluded: "Excluded", error: "Lookup failed",
};
type Filter = "all" | "decide" | "ok" | "excluded";

export function Stage03Resolve(props: StepProps) {
  const tools = toolsOf(props.integrations);
  const { features, reload, version, error, setError } = useFeatures(props.runId, props.stage);
  const { busy, run } = useAction(reload, setError);
  const [filter, setFilter] = useState<Filter>("all");
  const needs = (f: Feature) => ["ambiguous", "unmatched", "error"].includes(f.resolution);
  const shown = useMemo(() => features.filter((f) =>
    filter === "all" || (filter === "decide" ? needs(f) : filter === "ok" ? ["resolved", "manual"].includes(f.resolution)
      : f.resolution === "excluded")), [features, filter]);
  const counts = { all: features.length, decide: features.filter(needs).length,
    ok: features.filter((f) => ["resolved", "manual"].includes(f.resolution)).length,
    excluded: features.filter((f) => f.resolution === "excluded").length };
  const real = features.filter((f) => f.resolution !== "excluded");
  const editable = props.stage?.status === "awaiting_review";

  return (
    <StageShell {...props} hideWarnings={counts.decide === 0} changeKey={version} confirmLabel="Confirm features" nextTitle="Action per feature">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {editable && features.length > 0 && <ReadFromAll total={real.length} files={real.filter((f) => f.files_only).length} tools={tools} busy={busy} onAll={(v) => run(() => api.setFilesOnly(props.runId, null, v))} />}
      <div className="entries__bar">
        <div className="seg" role="tablist">
          {([["all", "All"], ["decide", "Needs a decision"], ["ok", "Ready"], ["excluded", "Excluded"]] as [Filter, string][]).map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={filter === k} className={filter === k ? "is-on" : ""}
              onClick={() => setFilter(k)}>{l} <span className="seg__n">{counts[k]}</span></button>
          ))}
        </div>
      </div>
      <ul className="cards">
        {shown.map((f) => (
          <li key={f.id} className={`card card--${f.resolution}`}>
            <div className="card__head">
              <div>
                <p className="card__title">{f.name ?? f.input_label}
                  {f.jira_key && <> {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.jira_key}</a> : <span className="muted">{f.jira_key}</span>}</>}
                </p>
                <p className="muted small">
                  You entered “{f.input_label}”
                  {f.issue_type ? `. ${f.issue_type}, ${f.jira_status ?? ""}` : ""}
                  {f.fix_versions.length ? `, ${f.fix_versions.join(", ")}` : ""}
                  {f.mock ? ". Mock data" : ""}
                </p>
              </div>
              <span className={`status status--res-${f.resolution}`}>{f.files_only && f.resolution === "manual" ? "Uploaded files" : RES_TEXT[f.resolution]}</span>
            </div>
            {f.jira_issues.length > 0 && (
              <details className="issue-list" open={f.jira_issues.length <= 5}>
                <summary>{f.jira_issues.length} Jira issues, documented as one feature</summary>
                <ul className="plain-list">
                  {f.jira_issues.map((i) => <li key={i.key}>{i.url ? <a href={i.url} target="_blank" rel="noreferrer">{i.key}</a> : <strong>{i.key}</strong>}
                    <span>{i.summary}</span><span className="muted small">{[i.type, i.status].filter(Boolean).join(", ")}</span></li>)}
                </ul>
              </details>
            )}
            {f.notes.map((n, i) => <p key={i} className="entry__note">{n}</p>)}
            {f.resolution !== "excluded" && <div className="feature-source">
              {editable && <ReadFrom label={f.label} filesOnly={f.files_only} tools={tools} busy={busy} onChange={(v) => run(() => api.setFilesOnly(props.runId, [f.id], v))} />}
              <FeatureFiles runId={props.runId} fid={f.id} label={f.label} files={f.files} needed={f.files_only} editable={editable} busy={busy} act={run} />
            </div>}
            {editable && <Decide f={f} runId={props.runId} busy={busy} auto={counts.decide <= 5} act={(body) => run(() => api.resolve(props.runId, f.id, body))} />}
          </li>
        ))}
        {shown.length === 0 && <li className="muted">Nothing here.</li>}
      </ul>
    </StageShell>
  );
}

type Act = (b: { action: string; key?: string; keys?: string[]; name?: string }) => void;

/** `auto`: open the list of matches by itself. Off when many features wait, so Jira is not asked for all of them at once. */
function Decide({ f, runId, busy, auto, act }: { f: Feature; runId: string; busy: boolean; auto: boolean; act: Act }) {
  const [key, setKey] = useState("");
  const decided = f.resolution === "resolved" || f.resolution === "manual";
  const [picking, setPicking] = useState<boolean | null>(null);
  const open = picking ?? (auto && !decided);
  useEffect(() => setPicking(null), [f.resolution, f.jira_key, f.jira_issues.length]);   // a choice was made: fold the list again
  if (f.resolution === "excluded") {
    return <div className="card__actions"><button type="button" className="link" disabled={busy} onClick={() => act({ action: "include" })}>Include again</button></div>;
  }
  const toggle = <button type="button" className="link" disabled={busy} aria-expanded={open} onClick={() => setPicking(!open)}>
    {open ? "Hide matches" : decided ? "Change Jira issues" : `Show possible matches${f.candidates.length ? ` (${f.candidates.length} Epic${f.candidates.length > 1 ? "s" : ""})` : ""}`}</button>;
  if (f.files_only) return <div className="card__actions"><button type="button" className="link" disabled={busy} onClick={() => act({ action: "exclude" })}>Exclude</button></div>;
  const picker = open && <IssuePicker runId={runId} f={f} busy={busy} onUse={(keys, name) => act({ action: "issues", keys, name })} />;
  if (decided) {
    return (
      <>
        <div className="card__actions">{toggle}
          <button type="button" className="link" disabled={busy} onClick={() => act({ action: "exclude" })}>Exclude</button></div>
        {picker}
      </>
    );
  }
  return (
    <div className="decide">
      {picker}
      <div className="decide__row">
        {toggle}
        <label className="sr-only" htmlFor={`key-${f.id}`}>Jira key</label>
        <input id={`key-${f.id}`} placeholder="Jira key, e.g. KB-1234" value={key} onChange={(e) => setKey(e.target.value.trim())} />
        <button type="button" className="secondary" disabled={busy || !/^[A-Za-z][A-Za-z0-9]+-\d+$/.test(key)}
          onClick={() => act({ action: "set_key", key })}>Look up</button>
        <button type="button" className="link" disabled={busy} onClick={() => act({ action: "manual", name: f.name ?? f.input_label })}>Keep by name without Jira</button>
        <button type="button" className="link" disabled={busy} onClick={() => act({ action: "exclude" })}>Exclude</button>
      </div>
    </div>
  );
}
