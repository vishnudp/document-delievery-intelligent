import { useEffect, useState } from "react";
import { api } from "../api";
import type { ModelInfo, ModelsResponse } from "../types";
import { useMissing } from "./ModelPolicy";

export const ROVO = "rovo";
export const modelName = (alias: string | null | undefined) => (alias === ROVO ? "Rovo" : alias ?? "");

/** The models of a project, for one task: what does it when nobody chooses, and what can be chosen. */
export function useModels(workspaceId: string | null, route: string) {
  const [all, setAll] = useState<ModelsResponse | null>(null);
  const load = async () => setAll(workspaceId ? await api.models({ workspaceId }).catch(() => null) : null);
  useEffect(() => { setAll(null); void load(); }, [workspaceId]); // eslint-disable-line react-hooks/exhaustive-deps
  const missing = useMissing((all?.models ?? []).filter((m) => m.allowed));
  const task = all?.tasks.find((t) => t.route === route);
  const why = (m: ModelInfo) => m.blocked_reason ?? (missing.has(m.alias) ? "not installed" : null);
  return { automatic: task?.now.find((a) => !missing.has(a)) ?? null, byModel: task?.by_model ?? true, rovo: all?.rovo ?? null, reload: load,
    models: (all?.models ?? []).filter((m) => m.configured).map((m) => ({ ...m, why: why(m) })) };
}

/** Choose a model for one piece of work. Rovo can always be chosen: while it is not ready, `onReady` gets false and the missing
 * steps are shown here. Other models that cannot answer now are listed with the reason. */
export function ModelPicker({ workspaceId, route, value, onChange, onReady, label = "Written by", disabled }: {
  workspaceId: string; route: string; value: string; onChange: (alias: string) => void; onReady?: (ok: boolean) => void; label?: string; disabled?: boolean;
}) {
  const { automatic, models, rovo, reload } = useModels(workspaceId, route);
  const blocked = value === ROVO ? models.find((m) => m.alias === ROVO)?.why ?? null : null;
  useEffect(() => { onReady?.(!blocked); }, [blocked]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <label className="inline-field">{label}
        <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          <option value="">As set in the project{automatic ? ` (now ${modelName(automatic)})` : ""}</option>
          {models.map((m) => <option key={m.alias} value={m.alias} disabled={!!m.why && m.alias !== ROVO}>{modelName(m.alias)}{m.alias !== ROVO && m.model ? ` (${m.model})` : ""}{m.why ? m.alias === ROVO ? " (set up first)" : `: ${m.why}` : ""}</option>)}
        </select>
      </label>
      {blocked && <RovoSetup why={blocked} rovo={rovo} workspaceId={workspaceId} onCheck={reload} />}
    </>
  );
}

const INSTALL = `curl -LO "https://acli.atlassian.com/linux/latest/acli_linux_amd64/acli"
chmod +x acli && mkdir -p ~/.local/bin && mv acli ~/.local/bin/`;

/** What is missing before Rovo can write, with a check that needs no restart. */
function RovoSetup({ why, rovo, workspaceId, onCheck }: { why: string; rovo: ModelsResponse["rovo"]; workspaceId: string; onCheck: () => Promise<void> }) {
  const [state, setState] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const install = rovo ? !rovo.installed : /not installed/.test(why);
  const keys = rovo ? [!rovo.email_set && "ROVO_EMAIL", !rovo.token_set && "ROVO_API_TOKEN"].filter(Boolean) : [];
  return (
    <div className="notice notice--warn small rovo-setup">
      <p><strong>Rovo cannot write yet.</strong> {install ? "Its command line tool is missing on the computer that runs this app. On Linux, run this there in a terminal:" : `The reason: ${why}.`}</p>
      {install && <>
        <pre>{INSTALL}</pre>
        {!!navigator.clipboard && <button type="button" className="link" onClick={() => navigator.clipboard.writeText(INSTALL).then(() => setCopied(true)).catch(() => undefined)}>{copied ? "Copied" : "Copy the commands"}</button>}
      </>}
      {keys.length > 0 && <p>Also put {keys.join(" and ")} into <code>backend/.env</code>.</p>}
      {/does not allow|must stay local|online/.test(why) && <p>Allow online models in the <a href={`#ws-${workspaceId}/settings/models`}>project settings</a>.</p>}
      <div className="actions actions--wrap">
        <button type="button" className="secondary" disabled={busy} onClick={async () => {
          setBusy(true);
          setState(null);
          try { const h = await api.modelHealth(ROVO); setState(h.ok ? null : `Not ready: ${h.detail}`); await onCheck(); } catch (e) { setState((e as Error).message); } finally { setBusy(false); }
        }}>{busy ? "Checking…" : "Check again"}</button>
        {state && <span className="bad" role="status">{state}</span>}
      </div>
    </div>
  );
}
