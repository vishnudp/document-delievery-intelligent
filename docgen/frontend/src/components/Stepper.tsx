import { Fragment, useState } from "react";
import { Term } from "../glossary";
import type { StageDef, StageRun, StageStatus } from "../types";

const STATUS_TEXT: Record<StageStatus, string> = {
  locked: "Not started",
  ready: "Ready",
  running: "Running",
  awaiting_review: "Awaiting review",
  completed: "Done",
  failed: "Failed",
  stale: "Stale",
  cancelled: "Cancelled",
};

/** The GAP analysis and the page User Manual are not steps. */
export const GAP_VIEW = 100;
export const MANUAL_VIEW = 101;
/** Continuous documentation (ContinuousDocs.tsx): change detection and update proposals for the published documents. */
export const CONTINUOUS_VIEW = 102;
/** Requirement runs: Clarify open questions (ClarifyQuestions.tsx), shown between steps 9 and 10. Not an engine step. */
export const CLARIFY_VIEW = 103;

interface Props {
  stages: StageDef[];
  runs: StageRun[] | null;
  selected: number;
  onSelect: (no: number) => void;
  /** Pages beside the steps that are switched off for the project. */ hide?: ("gap" | "manual" | "continuous")[];
  /** Requirement runs: the open questions after step 9, answered or not; null while unknown. Shows Clarify open questions. */
  clarify?: { open: number; answered: number } | null;
}

export function Stepper({ stages, runs, selected, onSelect, hide = [], clarify }: Props) {
  const run = (no: number) => runs?.find((r) => r.stage_no === no);
  const statusOf = (no: number): StageStatus =>
    runs?.find((r) => r.stage_no === no)?.status ?? (no === 1 ? "ready" : "locked");
  // a stage of several steps (requirement runs) opens and closes like a submenu: open while it holds the chosen step or work to do
  const [openPart, setOpenPart] = useState<Record<string, boolean>>({});
  const partSteps = (part: string) => stages.filter((x) => x.part === part);
  const partOpen = (part: string) => {
    const xs = partSteps(part);
    return openPart[part] ?? (xs.some((x) => x.no === selected) || xs.some((x) => ["ready", "running", "awaiting_review", "failed"].includes(statusOf(x.no))));
  };

  return (
    <nav className="rail" aria-label="Pipeline steps">
      <ol>
        {stages.map((s, i) => {
          const status = statusOf(s.no);
          const locked = status === "locked";
          const prev = stages.find((p) => p.no === s.depends_on[0]);
          const shown = (x: StageDef) => x.shown_no ?? String(x.no);
          // a stage of several steps (requirement runs): its name once, above its steps, as a button that opens and closes them
          let head = null;
          if (s.part && s.part !== stages[i - 1]?.part) {
            const xs = partSteps(s.part), done = xs.filter((x) => statusOf(x.no) === "completed").length, open = partOpen(s.part);
            const state = done === xs.length ? "completed" : xs.some((x) => statusOf(x.no) === "running") ? "running"
              : xs.some((x) => statusOf(x.no) !== "locked") ? "ready" : "locked";
            const here = xs.some((x) => x.no === selected);
            head = <li key={`part-${s.no}`} className={`step-part step-part--${state}${here ? " is-here" : ""}`}>
              <button type="button" className="step-part__btn" aria-expanded={open} onClick={() => setOpenPart({ ...openPart, [s.part!]: !open })}>
                <span className="step-part__no" aria-hidden="true">{shown(s).replace(/[a-z]$/, "")}</span>
                <span className="step-part__text"><span className="step-part__name">{s.part}</span>
                  <span className="step-part__sum">{done} of {xs.length} steps done</span></span>
                <span className="step-part__chev" aria-hidden="true">{open ? "▾" : "▸"}</span>
              </button></li>;
          }
          if (s.part && !partOpen(s.part)) return <Fragment key={s.no}>{head}</Fragment>;
          const lastSub = s.part && stages[i + 1]?.part !== s.part;
          return (
            <Fragment key={s.no}>{head}
            <li className={`step step--${status} step--${s.kind}${s.part ? " step--sub" : ""}${lastSub ? " step--sublast" : ""}${selected === s.no ? " is-selected" : ""}`}>
              <button
                type="button"
                className="step__btn"
                aria-current={selected === s.no ? "step" : undefined}
                title={locked && prev ? `${s.summary} Runs after step ${shown(prev)} (${prev.title}).` : s.summary}
                onClick={() => onSelect(s.no)}
              >
                <span className="step__marker" aria-hidden="true">
                  <span>{shown(s)}</span>
                </span>
                <span className="step__text">
                  <span className="step__title">{s.title}</span>
                  <span className="step__status">
                    {status === "completed" && run(s.no)?.output?.skipped ? "Not needed"
                      : status === "awaiting_review" ? <Term k="gate">{STATUS_TEXT[status]}</Term> : status === "stale" ? <Term k="stale">{STATUS_TEXT[status]}</Term> : STATUS_TEXT[status]}
                    {status === "running" && run(s.no)?.progress?.pct != null ? ` ${Math.round(run(s.no)!.progress!.pct!)}%` : ""}
                    {!s.implemented && status !== "locked" ? ", not built yet" : ""}
                  </span>
                </span>
              </button>
            </li>
            {s.no === 9 && clarify !== undefined && (() => {
              const ready = status === "completed", st = !ready || !clarify ? "locked" : clarify.open ? "ready" : "completed";
              return (
                <li className={`step step--${st} step--stage step--clarify${selected === CLARIFY_VIEW ? " is-selected" : ""}`}>
                  <button type="button" className="step__btn" aria-current={selected === CLARIFY_VIEW ? "step" : undefined} onClick={() => onSelect(CLARIFY_VIEW)}
                    title="Record the answers to the open questions, who gave them, when and how. Before the requirements are approved.">
                    <span className="step__marker" aria-hidden="true"><span>?</span></span>
                    <span className="step__text">
                      <span className="step__title">Clarify open questions</span>
                      <span className="step__status">{!ready ? `After step ${shown(s)}` : !clarify ? "…"
                        : clarify.open ? `${clarify.open} open, ${clarify.answered} answered` : clarify.answered ? `All ${clarify.answered} answered` : "No open questions"}</span>
                    </span>
                  </button>
                </li>
              );
            })()}
            </Fragment>
          );
        })}
        {runs && !hide.includes("gap") && (
          <li className="step step--after">
            <button type="button" className="step__btn" aria-current={selected === GAP_VIEW ? "step" : undefined} onClick={() => onSelect(GAP_VIEW)}
              title="Compares the requirements of a feature with its code. No step needs it.">
              <span className="step__marker" aria-hidden="true"><span>+</span></span>
              <span className="step__text">
                <span className="step__title">GAP analysis</span>
                <span className="step__status">{["completed", "stale"].includes(statusOf(10)) ? "Optional" : "Optional, after step 10"}</span>
              </span>
            </button>
          </li>
        )}
        {runs && !hide.includes("manual") && (
          <li className="step step--after">
            <button type="button" className="step__btn" aria-current={selected === MANUAL_VIEW ? "step" : undefined} onClick={() => onSelect(MANUAL_VIEW)}
              title="The User Manual, and the document with the screens of the running portal and the GAP analysis with Playwright. No step needs it.">
              <span className="step__marker" aria-hidden="true"><span>+</span></span>
              <span className="step__text">
                <span className="step__title">User Manual and Gap Analysis with Playwright</span>
                <span className="step__status">Optional</span>
              </span>
            </button>
          </li>
        )}
        {runs && !hide.includes("continuous") && (
          <li className="step step--after">
            <button type="button" className="step__btn" aria-current={selected === CONTINUOUS_VIEW ? "step" : undefined} onClick={() => onSelect(CONTINUOUS_VIEW)}
              title="Change detection, impact analysis and update proposals for the published documents. No step needs it.">
              <span className="step__marker" aria-hidden="true"><span>+</span></span>
              <span className="step__text">
                <span className="step__title">Continuous documentation</span>
                <span className="step__status">{statusOf(17) === "completed" ? "Optional" : "Optional, after publishing"}</span>
              </span>
            </button>
          </li>
        )}
      </ol>
    </nav>
  );
}
