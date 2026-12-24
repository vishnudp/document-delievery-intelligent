import { useEffect, useState } from "react";
import { di, type ReqCoverage } from "../delivery/client";
import { DocumentPreview } from "../components/DocumentPreview";
import type { DocMeta } from "../types";
import { api } from "../api";
import { StageShell, type StepProps } from "../components/StageShell";
import { GAP_VIEW } from "../components/Stepper";
import { CtaLabel } from "../components/FullScreen";

interface Report {
  features: { name: string; documents: { code: string; title: string; version: number; status: string; citations: number; unknowns: number; stale: boolean }[] }[];
  baselines: Record<string, { fingerprint: string; version: number; approved_by: string }>;
  approvals: { step: number; decision: string; actor: string; comment: string; at: string }[];
  publication: { pr_url: string; pr_state: string; mock: boolean; rollback: { how?: string } } | null;
  llm: { calls: number; cache_hits: number; rejected_by_guard: number; by_model: Record<string, number> };
  open: { unknown_parts: number; open_questions: number };
}

export function Stage18Complete(props: StepProps) {
  const r = props.stage?.output as Report | null;
  const [state, setState] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // requirement runs: is the backlog of this run in Delivery already? (a reader of Delivery may not see it: then the button stays)
  const [cov, setCov] = useState<ReqCoverage | null>(null);
  const handing = props.runKind === "requirements" && props.stage?.status === "completed";
  useEffect(() => {
    if (handing) di.requirementsSummary(props.workspaceId).then((s) => setCov(s.coverage ?? null)).catch(() => setCov(null));
  }, [handing, props.workspaceId]);
  // the documents of the run, to open each one from the list below
  const [docs, setDocs] = useState<DocMeta[]>([]);
  const [open, setOpen] = useState<DocMeta | null>(null);
  useEffect(() => {
    if (props.stage?.status === "completed") api.documents(props.runId).then((d) => setDocs(d.documents)).catch(() => setDocs([]));
  }, [props.runId, props.stage?.status]);
  const docOf = (code: string, version: number) => docs.find((x) => x.code === code && x.version === version) ?? docs.find((x) => x.code === code);
  const inDelivery = cov && cov.run_id === props.runId && cov.with_story > 0 ? cov : null;
  const pr = r?.publication;
  async function refresh() {
    setBusy(true);
    try { const now = await api.refreshPr(props.runId); setState(now.pr_state); setConflict(now.conflict); } finally { setBusy(false); }
  }
  async function mockMerge() {
    const n = Number(pr?.pr_url.split("/").pop());
    await api.mockMergePr(n);
    await refresh();
  }
  return (
    <StageShell {...props} nextTitle="Monitor source changes">
      {props.runKind === "requirements" && props.stage?.status === "completed" && (
        <div className="notice handover">
          {inDelivery ? <p><strong>Handed over to Delivery.</strong> {inDelivery.with_story} of {inDelivery.requirements} approved requirements have a story
            in the Delivery backlog{inDelivery.without_story.length ? `; ${inDelivery.without_story.length} have none yet` : ""}.</p>
            : <p><strong>Hand over to Delivery.</strong> Propose the Delivery backlog from the requirements approved in this run: an epic for each product
              area and a story for each requirement, with its acceptance criteria. Nothing is created until somebody who may approve delivery decisions
              approves it in Decisions.</p>}
          <div className="actions handover__actions">
            <a className="primary btn-link handover__cta" href={`#ws-${props.workspaceId}/delivery/requirements`}>
              {inDelivery ? (inDelivery.without_story.length ? "Propose the rest of the backlog" : "Open the backlog in Delivery") : "Propose the Delivery backlog"} →</a>
            <a className="cta-pill" href={api.reportUrl(props.runId)}><CtaLabel icon="download" text="Completion report" /></a>
          </div>
        </div>
      )}
      {r && (
        <>
          {pr && (
            <div className="notice">
              <p>Pull request <a href={pr.pr_url} target="_blank" rel="noreferrer">{pr.pr_url}</a> is <strong>{state ?? pr.pr_state}</strong>{pr.mock ? " (mock)" : ""}.</p>
              {conflict && <p className="warn-text">{conflict}</p>}
              <div className="actions">
                <button type="button" className="secondary" disabled={busy} onClick={refresh}>Check pull request status</button>
                {pr.mock && (state ?? pr.pr_state) === "open" && <button type="button" className="link" onClick={mockMerge}>Simulate merging (mock only)</button>}
                <a className="link" href={api.reportUrl(props.runId)}>Download the completion report</a>
              </div>
            </div>
          )}
          {!pr && <p className="small">Not published. The documents are under Features and documents, and can be downloaded there.{" "}
            <a href={api.reportUrl(props.runId)}>Download the completion report</a></p>}
          {props.stage?.status === "completed" && (
            <section className="block">
              <h2>Compare the features with the code?</h2>
              <p className="small">The documents are finished. If you want, the GAP analysis checks whether the requirements of a feature are in its code.
                You choose the features, the repositories and branches, and how much the model checks. The result becomes the Implementation column of the SDD, as a new draft.</p>
              <button type="button" className="secondary" onClick={() => props.onGoto?.(GAP_VIEW)}>Choose features to check</button>
            </section>
          )}
          <section className="block">
            <h2>Documents</h2>
            <div className="table-wrap"><table>
              <thead><tr><th>Feature</th><th>Document</th><th>Version</th><th>Status</th><th>Sources cited</th><th>Unknown parts</th></tr></thead>
              <tbody>{r.features.flatMap((f) => f.documents.map((d) => (
                <tr key={f.name + d.code}><td>{f.name}</td><td>{(() => { const m = docOf(d.code, d.version); return m
                  ? <button type="button" className="link doclink" onClick={() => setOpen(m)} aria-label={`Open ${d.title}`}>{d.code} {d.title}</button>
                  : <>{d.code} {d.title}</>; })()}</td><td>v{d.version}</td><td>{d.status}</td><td>{d.citations}</td><td>{d.unknowns || "–"}</td></tr>
              )))}</tbody>
            </table></div>
          </section>
          {open && <DocumentPreview doc={{ ...open, run_id: props.runId }} onClose={() => setOpen(null)} />}
          <section className="block">
            <h2>How it was approved</h2>
            <ol className="history">{r.approvals.map((a, i) => (
              <li key={i}>Step {a.step}: {a.decision.replace("_", " ")} by {a.actor}, {new Date(a.at).toLocaleString()}{a.comment ? `: “${a.comment}”` : ""}</li>
            ))}</ol>
            <dl className="facts">{Object.entries(r.baselines).map(([k, b]) => (
              <div key={k}><dt>{k} baseline</dt><dd>v{b.version} <code>{b.fingerprint.slice(0, 12)}</code>, {b.approved_by}</dd></div>
            ))}</dl>
          </section>
          <section className="block">
            <h2>Model use</h2>
            <p className="small">{r.llm.calls} calls ({Object.entries(r.llm.by_model).map(([m, n]) => `${m}: ${n}`).join(", ") || "none"}),
              {" "}{r.llm.cache_hits} answered from cache, {r.llm.rejected_by_guard} replies rejected by the validator and corrected or dropped.
              {" "}{r.open.unknown_parts} part(s) published as “not stated in the approved sources”, {r.open.open_questions} open question(s).</p>
          </section>
        </>
      )}
    </StageShell>
  );
}
