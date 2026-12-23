import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import type { RunKind, StageDef, StageEvent, StageRun } from "../types";
import { ModelPicker } from "./ModelPicker";
import { Regenerate } from "./Regenerate";
import { ProgressPanel } from "./ProgressPanel";

/** How many steps the open run has: 19 for documentation, fewer for a requirements run (stages of its kind from /api/stages?kind=). */
/** The steps of the run on the screen, so every place names a step the same way: its shown number ("9a") and the count of stages. */
export const Steps = createContext<StageDef[]>([]);
export function useSteps() {
  const list = useContext(Steps);
  // a step this run leaves out (code analysis in a requirement run) is named by the step before it
  const shown = (no: number) => (list.find((s) => s.no === no) ?? [...list].reverse().find((s) => s.no < no))?.shown_no ?? String(no);
  return { list, shown, step: (no: number) => `step ${shown(no)}`, count: list[0]?.stage_count ?? (list.length || 19), next: (no: number) => list.find((s) => s.no > no) };
}
/** "Step 5 of 19", or of the steps of a requirements run. */
export function StepLine({ no, gate }: { no: number; gate?: boolean }) {
  const { shown, count, list } = useSteps();
  const part = list.find((s) => s.no === no)?.part;
  return <p className="panel__step">Step {shown(no)} of {count}{part ? ` · ${part}` : ""}{gate ? ", approval gate" : ""}</p>;
}

export interface StepProps {
  /** What is switched on in the project: jira, confluence, github. */
  integrations: string[];
  def: StageDef;
  runId: string;
  stage: StageRun | undefined;
  events: StageEvent[];
  workspaceId: string;
  onChanged: () => Promise<void>;
  onContinue: () => void;
  nextTitle?: string;
  /** Open another step (for example step 13 after sending documents back). */
  onGoto?: (n: number) => void;
  /** The first unfinished step before this one, when this one cannot run yet. */
  waitsFor?: StageDef;
  /** Every step of the run, to say what a change leads to. */
  stages?: StageRun[];
  /** The step that was opened for a change that was not made yet. */
  reopened?: number | null;
  /** A new run was created (update run from step 19). */
  onRunCreated?: () => Promise<void>;
  /** documentation or requirements (BRD, PRD, FRS). */
  runKind?: RunKind;
}

const STATUS_LINE: Record<string, string> = {
  ready: "Ready to run.",
  stale: "An earlier step changed, so this step's result is out of date. Run it again.",
  failed: "The last attempt failed. Fix the cause shown below and run it again.",
};

/** Shown on a step that was opened before its turn. */
export function Waiting({ title, no, onOpen }: { title: string; no: number; onOpen?: () => void }) {
  const { shown } = useSteps();
  return (
    <div className="run-box">
      <p className="run-box__text">{title}</p>
      {onOpen && <button type="button" className="secondary" onClick={onOpen}>Open step {shown(no)}</button>}
    </div>
  );
}

/**
 * Frame shared by steps 3-10: heading, run button, live progress, the step's own content,
 * and the right footer for its state (confirm, decide, continue).
 */
export function StageShell(props: StepProps & {
  children?: ReactNode;
  /** Content is shown only once the step has produced output. */
  hasOutput?: boolean;
  runExtras?: ReactNode;
  startInputs?: Record<string, unknown>;
  /** The model chosen by the step's own picker. */
  startModel?: string;
  /** Offer a choice of model for this run of the step: the task it does. */
  modelRoute?: string;
  /** Keep showing the content while the step runs. */
  showWhileRunning?: boolean;
  /** Called before confirming, e.g. to refresh data. */
  confirmLabel?: string;
  changeKey?: number;
  /** Ask first and say what would happen, before documents that exist are written again. */
  askFirst?: boolean;
  /** The screen shows its own live version of the warnings. */
  hideWarnings?: boolean;
}) {
  const { def, runId, stage, events, onChanged, onContinue } = props;
  const status = stage?.status ?? "locked";
  const steps = useSteps();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runnable = ["ready", "failed", "stale"].includes(status);
  const [changing, setChanging] = useState(false);
  const [model, setModel] = useState(stage?.model_override ?? "");
  // The step's own record of the model it ran with: after a reload or a failure, "Run again" uses the same model.
  useEffect(() => { if (stage?.model_override) setModel(stage.model_override); }, [stage?.model_override]);
  const [ready, setReady] = useState(true);
  const [asking, setAsking] = useState(false);
  const rerunnable = status === "awaiting_review" && def.mode === "input";
  const stopped = status === "failed" && !!stage?.error?.startsWith("Stopped by");

  async function start(inputs?: Record<string, unknown>) {
    setBusy(true);
    setError(null);
    try {
      await api.startStage(runId, def.no, (props.startModel ?? model) || null, inputs ?? props.startInputs);
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setChanging(false);
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel panel--wide">
      <header className="panel__head">
        <StepLine no={def.no} gate={def.kind === "gate"} />
        <h1>{def.title}</h1>
        <p className="lede">{def.summary}</p>
        {status === "completed" && !changing && (
          <button type="button" className="secondary panel__change" onClick={() => setChanging(true)}>Change this step</button>
        )}
      </header>

      {changing && status === "completed" && (
        <ChangeStep def={def} stages={props.stages ?? []} busy={busy} onClose={() => setChanging(false)} onOpen={() => act(() => api.reopenStage(runId, def.no))} />
      )}
      {props.reopened === def.no && status !== "running" && (
        <PutBack runId={runId} onDone={onChanged} />
      )}
      {status === "locked" && props.waitsFor && (
        <Waiting title={`Nothing to show yet. This step runs after ${steps.step(props.waitsFor.no)} (${props.waitsFor.title})${steps.next(props.waitsFor.no)?.no !== def.no ? " and the steps in between" : ""}.`}
          no={props.waitsFor.no} onOpen={props.onGoto && (() => props.onGoto!(props.waitsFor!.no))} />
      )}
      {runnable && (
        <div className="run-box">
          <p className="run-box__text">{stopped ? "The step was stopped. Choose a model if you like, and run it again to go on." : STATUS_LINE[status]}</p>
          {props.runExtras}
          {props.modelRoute && <ModelPicker workspaceId={props.workspaceId} route={props.modelRoute} value={model} onChange={setModel} onReady={setReady} label="Model" />}
          <button type="button" className="primary" disabled={busy || !ready} onClick={() => (props.askFirst ? setAsking(true) : start())}>
            {status === "failed" || status === "stale" ? `Run again: ${def.start_label.toLowerCase()}` : def.start_label}
          </button>
        </div>
      )}
      {asking && <Regenerate documents={[]} whole workspaceId={props.workspaceId} route={props.modelRoute ?? "long_document"} title={`Run ${steps.step(def.no)} again?`} confirm={`Run ${steps.step(def.no)}`}
        check={() => api.previewRun(runId, [], model || null, true)} onClose={() => setAsking(false)}
        onStart={async () => { await api.startStage(runId, def.no, model || null, props.startInputs); await onChanged(); }} />}
      {status === "failed" && stage?.error && <div className={stopped ? "notice" : "notice notice--error"} role={stopped ? "status" : "alert"}>{stage.error}</div>}
      {error && <div className="notice notice--error" role="alert">{error}</div>}

      {status === "running" && (
        <div className="run-box">
          <p className="run-box__text">Taking too long, or the computer is getting busy? Stop the step: what is finished is kept, and you can run it again later.</p>
          <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.stopStage(runId, def.no))}>Stop this step</button>
        </div>
      )}
      <ProgressPanel stage={stage} events={events} openLog={status === "running"} />

      {stage?.warnings?.length && status !== "running" && !props.hideWarnings ? (
        <ul className="warnings">{stage.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
      ) : null}

      {(status === "running" ? props.showWhileRunning : props.hasOutput ?? !!stage?.output) && props.children}

      {status === "failed" && (def.no === 14 || def.no === 16) && !!stage?.output && (
        <ContinueAnyway runId={runId} stageNo={def.no} onDone={async () => { await onChanged(); onContinue(); }}
          text={def.no === 14 ? "Continue with the known errors" : "Continue with the broken links"}
          hint={def.no === 14 ? `The errors stay visible in ${steps.step(15)}, where you decide about each document.` : "The links stay in the report."} />
      )}
      {(def.no === 16 || def.no === 17) && ["ready", "failed", "stale", "awaiting_review"].includes(status) && (
        <div className="run-box">
          <p className="run-box__text">You do not have to publish. The documents stay in the app and can be downloaded.</p>
          <button type="button" className="secondary" disabled={busy} onClick={async () => {
            setBusy(true);
            setError(null);
            try { await api.finishWithoutPublishing(runId); await onChanged(); props.onGoto?.(18); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
          }}>Finish without publishing</button>
        </div>
      )}

      {status === "awaiting_review" && def.mode === "input" && (
        <ConfirmBar runId={runId} stageNo={def.no} label={props.confirmLabel} changeKey={props.changeKey}
          onDone={async () => { await onChanged(); onContinue(); }}
          extra={rerunnable ? <button type="button" className="secondary" disabled={busy} onClick={() => start()}>
            {def.start_label} again</button> : null} />
      )}
      {status === "completed" && (
        <div className="actions">
          {def.no < 19 && <button type="button" className="primary" onClick={onContinue}>
            Continue to {steps.step(steps.next(def.no)?.no ?? def.no + 1)}{(steps.next(def.no)?.title ?? props.nextTitle) ? `: ${steps.next(def.no)?.title ?? props.nextTitle}` : ""}</button>}
        </div>
      )}
    </section>
  );
}

/** A step was opened and nothing has been changed yet: it can be closed again without running anything. */
export function PutBack({ runId, onDone }: { runId: string; onDone: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="run-box">
      <p className="run-box__text">This step is open for changes. If there is nothing to change after all, put it back: every step is then as it was.</p>
      <button type="button" className="secondary" disabled={busy} onClick={async () => {
        setBusy(true);
        setError(null);
        try { await api.undoReopen(runId); await onDone(); } catch (e) { setError((e as Error).message); setBusy(false); }
      }}>Put it back</button>
      {error && <p className="field__error" role="alert">{error}</p>}
    </div>
  );
}

/** Says what changing a finished step leads to, before it is opened. */
function ChangeStep({ def, stages, busy, onOpen, onClose }: { def: StageDef; stages: StageRun[]; busy: boolean; onOpen: () => void; onClose: () => void }) {
  const { shown, step, list } = useSteps();
  const later = stages.filter((s) => s.stage_no > def.no && s.output && (!list.length || list.some((x) => x.no === s.stage_no))).map((s) => s.stage_no);
  const last = later[later.length - 1];
  return (
    <div className="run-box">
      <div className="run-box__text">
        <p><strong>{def.kind === "gate" ? "Open this approval again?" : "Open this step again?"}</strong></p>
        <p className="small">{later.length === 0 ? "No later step has run yet." : `Step${later.length > 1 ? `s ${shown(later[0])} to ${shown(last)}` : ` ${shown(last)}`} will have to run again, with their approvals.`}{" "}
          Nothing is deleted, and you can put the step back as long as you have changed nothing.
          {last > 12 && ` To write documents again or to add some, you do not need this: use Regenerate in ${step(13)} or ${shown(15)}, or tick them in ${step(5)}.`}</p>
      </div>
      <button type="button" className="primary" disabled={busy} onClick={onOpen}>{busy ? "Opening…" : "Open it"}</button>
      <button type="button" className="secondary" disabled={busy} onClick={onClose}>Cancel</button>
    </div>
  );
}

/** Go on although something is open. What was decided on the way is recorded in the run. */
function ContinueAnyway({ runId, stageNo, onDone, text = "Continue anyway", hint }: {
  runId: string; stageNo: number; onDone: () => Promise<void>; text?: string; hint?: string;
}) {
  const [can, setCan] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.check(runId, stageNo).then((r) => setCan(r.can_proceed)).catch(() => setCan(false)); }, [runId, stageNo]);
  if (!can) return null;
  return (
    <>
      <div className="actions">
        <button type="button" className="secondary" disabled={busy} onClick={async () => {
          setBusy(true);
          setError(null);
          try { await api.proceed(runId, stageNo); await onDone(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
        }}>{text}</button>
        {hint && <span className="small muted">{hint}</span>}
      </div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
    </>
  );
}

const DEFAULTS: Record<number, string> = {
  3: "Features without a decision are kept by name, without a Jira issue.",
  4: "The chosen actions are kept.",
  5: "Features without a document get all standard ones, and documents that others need are added.",
  6: "Missing sources are recorded as missing, suggested branches are used, and repositories that cannot be read are left out.",
};

function ConfirmBar({ runId, stageNo, label, onDone, extra, changeKey }: {
  runId: string; stageNo: number; label?: string; onDone: () => Promise<void>; extra?: ReactNode; changeKey?: number;
}) {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.check(runId, stageNo).then((r) => setProblems(r.problems)).catch(() => setProblems([]));
  }, [runId, stageNo, changeKey]);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api.confirm(runId, stageNo);
      await onDone();
    } catch (e) {
      setError((e as Error).message);
      if (e instanceof ApiError && e.problems.length) setProblems(e.problems);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="confirm">
      {problems.length > 0 && (
        <div className="notice notice--warn">
          <p><strong>Before you can confirm:</strong></p>
          <ul>{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      )}
      {error && problems.length === 0 && <div className="notice notice--error" role="alert">{error}</div>}
      <div className="actions">
        <button type="button" className="primary" disabled={busy || problems.length > 0} onClick={confirm}>
          {label ?? "Confirm and continue"}
        </button>
        {extra}
      </div>
      {problems.length > 0 && <ContinueAnyway runId={runId} stageNo={stageNo} onDone={onDone} hint={DEFAULTS[stageNo]} />}
    </div>
  );
}
