import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Classification, LLMPolicy, ModelInfo, ModelsResponse, ModelTask } from "../types";
import { modelName, ROVO } from "./ModelPicker";

const CLASSIFICATIONS: { value: Classification; label: string; hint: string }[] = [
  { value: "public", label: "Public", hint: "Already published material" },
  { value: "internal", label: "Internal", hint: "Default for product documentation" },
  { value: "confidential", label: "Confidential", hint: "Rovo and online models only if you allow them" },
  { value: "restricted", label: "Restricted", hint: "Always stays on local models" },
];
const EVERY = "*";
const WRITING = "long_document";

/** A new project: Rovo does every task as soon as it is set up. */
export const NEW_POLICY: LLMPolicy = { allow_online: true, data_classification: "internal", route_overrides: {} };

/** Online models are never used for restricted data, whatever the box says. */
export const cleanPolicy = (p: LLMPolicy): LLMPolicy => ({ ...p, allow_online: p.allow_online && p.data_classification !== "restricted" });

/** A policy in one line, for where it is folded away. */
export function policySummary(p: LLMPolicy): string {
  const { [EVERY]: every, ...own } = p.route_overrides;
  const n = Object.keys(own).length;
  return [`${CLASSIFICATIONS.find((c) => c.value === p.data_classification)?.label ?? p.data_classification} data`,
    cleanPolicy(p).allow_online ? "Rovo and online models allowed" : "local models only",
    `${every ? modelName(every) : cleanPolicy(p).allow_online ? "Rovo" : "the first local model"} for every task${n ? `, ${n} with a model of ${n > 1 ? "their" : "its"} own` : ""}`].join(", ");
}

/** Local models of the configuration that are not on this computer. They cannot answer, so they cannot be chosen. */
export function useMissing(models: ModelInfo[]): Set<string> {
  const [missing, setMissing] = useState<Set<string>>(new Set());
  const local = models.filter((m) => m.locality === "local").map((m) => m.alias).join(" ");
  useEffect(() => {
    let on = true;
    Promise.all(local.split(" ").filter(Boolean).map((a) => api.modelHealth(a).then((h) => (h.ok ? null : a)).catch(() => null)))
      .then((x) => { if (on) setMissing(new Set(x.filter((a): a is string => !!a))); });
    return () => { on = false; };
  }, [local]);
  return missing;
}

/** Which models may be used for a project, and which one does each task. `onUsable`: false when this policy leaves no model. */
export function ModelPolicy({ value, onChange, onUsable, projectId }: {
  value: LLMPolicy; onChange: (p: LLMPolicy) => void; onUsable?: (ok: boolean) => void; /** Its own document types are listed too. */ projectId?: string;
}) {
  const [models, setModels] = useState<ModelsResponse | null>(null);
  const { data_classification: classification, route_overrides: overrides } = value;
  const online = cleanPolicy(value).allow_online;
  useEffect(() => {
    api.models({ allowOnline: online, classification, projectId }).then(setModels).catch(() => setModels(null));
  }, [online, classification, projectId]);
  const allowed = useMemo(() => (models?.models ?? []).filter((m) => m.allowed), [models]);
  const missing = useMissing(allowed);
  // Drop choices that point at models the current policy no longer allows.
  useEffect(() => {
    if (!models) return; // not loaded yet
    const ok = new Set(allowed.map((m) => m.alias));
    // Rovo stays chosen while its tool is not installed yet; until then the own model does the work
    const kept = Object.fromEntries(Object.entries(overrides).filter(([, alias]) => ok.has(alias) || (alias === ROVO && online)));
    if (Object.keys(kept).length !== Object.keys(overrides).length) onChange({ ...value, route_overrides: kept });
    onUsable?.(allowed.length > 0);
  }, [models]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div className="field">
        <label htmlFor="ws-class">Data classification</label>
        <select id="ws-class" value={classification} onChange={(e) => onChange({ ...value, data_classification: e.target.value as Classification })}>
          {CLASSIFICATIONS.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
        <p className="field__hint">{CLASSIFICATIONS.find((c) => c.value === classification)?.hint}</p>
      </div>
      <label className="check">
        <input type="checkbox" checked={online} disabled={classification === "restricted"}
          onChange={(e) => onChange({ ...value, allow_online: e.target.checked })} />
        <span>Allow Rovo and other online models <span className="muted small tasks__hint">What a task reads, such as Jira texts and parts of the code, is then sent to Atlassian or the provider of the model.
          Untick it to keep everything on your own models.</span></span>
      </label>
      {classification === "restricted" && <p className="muted small">Restricted data always stays on local models.</p>}
      {models?.rovo && online && <RovoStatus rovo={models.rovo} />}
      {models && <Tasks models={models} allowed={allowed} missing={missing} online={online} overrides={overrides} set={(route, alias) => {
        const next = { ...overrides };
        if (alias) next[route] = alias; else delete next[route];
        onChange({ ...value, route_overrides: next });
      }} />}
      <h2 className="settings__h">All models</h2>
      <ModelList models={models?.models ?? []} missing={missing} />
    </>
  );
}

/** Whether Rovo can answer, and what is missing when it cannot. */
function RovoStatus({ rovo }: { rovo: NonNullable<ModelsResponse["rovo"]> }) {
  const [check, setCheck] = useState<{ ok: boolean; detail: string } | "busy" | null>(null);
  const missing = [!rovo.installed && "its command line tool is not installed", !rovo.email_set && "ROVO_EMAIL is not set", !rovo.token_set && "ROVO_API_TOKEN is not set", rovo.refused].filter(Boolean);
  return (
    <div className={`notice small ${missing.length ? "notice--warn" : ""}`}>
      <p>{missing.length ? <><strong>Rovo is not ready: {missing.join(", ")}.</strong> Until then your own model does its tasks.{!rovo.refused && <> The email and the token go into <code>backend/.env</code>,
        not into this page. The README says how, under “Writing with Rovo”.</>}</>
        : "Rovo is set up. Each request uses Rovo credits of your Atlassian site. When Rovo does not answer, your own model takes over."}</p>
      {rovo.installed && <div className="actions actions--wrap">
        <button type="button" className="secondary" disabled={check === "busy"} onClick={async () => {
          setCheck("busy");
          try { setCheck(await api.modelHealth(ROVO)); } catch (e) { setCheck({ ok: false, detail: (e as Error).message }); }
        }}>{check === "busy" ? "Checking…" : "Check connection"}</button>
        {check && check !== "busy" && <span className={check.ok ? "" : "bad"} role="status">{check.ok ? "Connected: " : "Not connected: "}{check.detail}</span>}
      </div>}
    </div>
  );
}

/** One row for everything a model does: the tasks, and every type of document. */
function Tasks({ models, allowed, missing, online, overrides, set }: {
  models: ModelsResponse; allowed: ModelInfo[]; missing: Set<string>; online: boolean; overrides: Record<string, string>; set: (route: string, alias: string) => void;
}) {
  const usable = (a: string) => allowed.some((m) => m.alias === a) && !missing.has(a);
  const rovo = online && !!models.rovo;
  // what a row without a choice follows, in the words of the page
  const inherited = (t: ModelTask): [string, string] => {
    if (t.document && overrides[WRITING]) return [overrides[WRITING], "as All documents"];
    if (overrides[EVERY]) return [overrides[EVERY], "as Every task"];
    return [rovo ? ROVO : t.chain.find(usable) ?? "", "default"];
  };
  const worker = (t: ModelTask) => {
    const own = overrides[t.route] ?? inherited(t)[0];
    return usable(own) ? own : t.chain.find(usable) ?? null;
  };
  const options = models.models.filter((m) => m.configured && (m.allowed || m.alias === ROVO)).map((m) => {
    const why = m.alias === ROVO ? (!online ? "not allowed above" : m.allowed ? "" : "not ready yet") : missing.has(m.alias) ? "not installed" : "";
    return <option key={m.alias} value={m.alias} disabled={!!why && !(m.alias === ROVO && online)}>{modelName(m.alias)}{m.alias !== ROVO && m.model ? ` (${m.model})` : ""}{why ? `: ${why}` : ""}</option>;
  });
  const row = (route: string, title: string, where: string, hint: string, first: string, now: string | null) => (
    <tr key={route}>
      <td><label htmlFor={`task-${route}`}>{title}</label> <span className="muted small">{where}</span>{hint && <span className="muted small tasks__hint">{hint}</span>}</td>
      <td><select id={`task-${route}`} value={overrides[route] ?? ""} onChange={(e) => set(route, e.target.value)}><option value="">{first}</option>{options}</select></td>
      <td className="small">{now === null ? <span className="bad">No model</span> : modelName(now)}</td>
    </tr>
  );
  const taskRow = (t: ModelTask, hint = t.hint) => {
    const [alias, from] = inherited(t);
    return row(t.route, t.title, t.where, hint, `${modelName(alias) || "None"} (${from})`, worker(t));
  };
  const general = models.tasks.filter((t) => !t.document && t.route !== WRITING);
  const writing = models.tasks.find((t) => t.route === WRITING);
  const documents = models.tasks.filter((t) => t.document);
  const head = (text: string) => <tr className="tasks__group"><th colSpan={3} scope="colgroup">{text}</th></tr>;
  return (
    <section className="tasks">
      <h2 className="settings__h">Model for each task</h2>
      <p className="muted small">A choice further down wins over the ones above it. When the chosen model does not answer, the next one that can takes over; a task with a local model never goes to an online one.</p>
      <div className="table-wrap"><table className="tasks__table">
        <thead><tr><th>Task</th><th>Model</th><th>Does it now</th></tr></thead>
        <tbody>
          {row(EVERY, "Every task", "", "Used wherever nothing else is chosen below.", rovo ? "Rovo (default)" : "First local model that answers (default)", writing ? worker({ ...writing, route: EVERY }) : null)}
          {head("Analysis")}
          {general.map((t) => taskRow(t))}
          {head("Documents")}
          {writing && row(WRITING, "All documents", "Step 13", "Every type of document below that has no choice of its own.",
            `${modelName(inherited(writing)[0]) || "None"} (${inherited(writing)[1]})`, worker(writing))}
          {documents.map((t) => (t.by_model ? taskRow(t) : (
            <tr key={t.route}><td>{t.title} <span className="muted small">{t.where}</span></td><td className="muted small" colSpan={2}>Built from approved data, no model</td></tr>)))}
        </tbody>
      </table></div>
      {models.by_rules.length > 0 && (
        <details className="small tasks__rules"><summary>{models.by_rules.length} steps use no model</summary>
          <p className="muted">They work with rules, or wait for a person.</p>
          <ul>{models.by_rules.map((s) => <li key={s.no}>Step {s.no}: {s.title}</li>)}</ul></details>
      )}
    </section>
  );
}

function ModelList({ models, missing }: { models: ModelInfo[]; missing: Set<string> }) {
  if (!models.length) return null;
  return (
    <ul className="model-list">
      {models.map((m) => (
        <li key={m.alias} className={m.allowed && !missing.has(m.alias) ? "" : "is-off"}>
          <span className="model-list__name">{modelName(m.alias)}</span>
          <span className={`tag tag--${m.locality}`}>{m.locality === "local" ? "Local" : "Online"}</span>
          <span className="muted small">{!m.allowed ? m.blocked_reason : missing.has(m.alias) ? `${m.model}, not installed. Install it with: ollama pull ${m.model}` : m.model ?? ""}</span>
        </li>
      ))}
    </ul>
  );
}
