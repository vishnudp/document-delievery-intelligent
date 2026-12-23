import { useEffect, useState } from "react";
import { api } from "../api";
import type { AddedModel, NewModel, PlatformModels } from "../types";

const SERVICES: Record<string, { title: string; kind: "openai" | "anthropic"; address: string; example: string }> = {
  openai: { title: "OpenAI", kind: "openai", address: "https://api.openai.com/v1", example: "The name in the list of OpenAI" },
  gemini: { title: "Google Gemini", kind: "openai", address: "https://generativelanguage.googleapis.com/v1beta/openai", example: "The name in the list of Google" },
  anthropic: { title: "Anthropic (Claude)", kind: "anthropic", address: "", example: "The name in the list of Anthropic" },
  other: { title: "Another service with the same interface as OpenAI", kind: "openai", address: "", example: "As the service calls it" },
};
const gb = (n: number | null) => (n ? `${(n / 1e9).toFixed(1)} GB` : "");

/** The form for one more model. `server`: what Ollama has here (for the platform); without it only online services can be added. */
export function AddModel({ server, reload, onlyFor, save, onDone, onClose }: {
  server?: PlatformModels; reload?: () => Promise<unknown>;
  /** The name of the organisation that may be the only one to get it. */ onlyFor?: string;
  save: (m: NewModel, only: boolean) => Promise<AddedModel>; onDone: (m: AddedModel, only: boolean) => Promise<unknown>; onClose: () => void;
}) {
  const [where, setWhere] = useState<"ollama" | "own" | "online">(server ? "ollama" : "online");
  const [service, setService] = useState("openai");
  const [f, setF] = useState({ model: "", alias: "", address: "", token: "" });
  const [only, setOnly] = useState(false);
  const [wanted, setWanted] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const put = (x: Partial<typeof f>) => { setError(null); setF({ ...f, ...x }); };
  const s = SERVICES[service];
  const loading = server?.downloads.find((d) => d.running);
  useEffect(() => { if (!loading || !reload) return; const t = setInterval(() => void reload(), 2000); return () => clearInterval(t); }, [!!loading, reload]); // eslint-disable-line react-hooks/exhaustive-deps
  const kind = where === "online" ? s.kind : where;
  const address = where === "own" ? f.address : where === "online" ? s.address || f.address : "";
  const ready = f.model.trim() && (where === "ollama" || ((kind === "anthropic" || address.trim()) && (where === "own" || f.token.trim())));
  async function go() {
    setBusy(true);
    setError(null);
    try {
      const m = await save({ kind, model: f.model.trim(), alias: f.alias.trim(), address: address.trim(), token: where === "ollama" ? "" : f.token.trim() }, only);
      await onDone(m, only);
      onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function download(stop?: string) {
    setError(null);
    try { if (stop) await api.stopDownload(stop); else { await api.downloadModel(wanted.trim()); setWanted(""); } await reload?.(); } catch (e) { setError((e as Error).message); }
  }
  return (
    <div className="add-model platform-fields" role="group" aria-label="Add a model">
      {server && <label><span>Where it runs</span><select value={where} onChange={(e) => { setWhere(e.target.value as typeof where); put({ model: "" }); }}>
        <option value="ollama">On this server (Ollama)</option><option value="own">On another server of our own</option><option value="online">At an online service</option></select></label>}
      {where === "ollama" && server && <>
        {server.problem ? <p className="field__error">{server.problem}</p> : <label><span>Installed model</span><select value={f.model} onChange={(e) => put({ model: e.target.value })}>
          <option value="">Choose a model</option>{server.installed.map((m) => <option key={m.name} value={m.name}>{[m.name, gb(m.size)].filter(Boolean).join(", ")}</option>)}</select></label>}
        {!server.problem && <div><span className="add-model__label">Not in the list? Download it</span>
          <div className="row-actions"><input aria-label="Name of the model in the library of Ollama" value={wanted} placeholder="gemma3:12b" autoCapitalize="none" autoComplete="off" onChange={(e) => setWanted(e.target.value)} />
            <button type="button" className="secondary" disabled={!!loading || wanted.trim().length < 2} onClick={() => download()}>Download</button></div>
          <small className="muted">Names are at ollama.com/library. Large models need many GB of disk and memory.</small>
          {server.downloads.map((d) => <p key={d.name} className={d.error ? "field__error" : "small"} role="status">{d.name}: {d.error ?? (d.finished ? "downloaded. Choose it above." : d.total ? `${Math.floor((100 * d.done) / d.total)} % of ${gb(d.total)}` : "starting…")}{" "}
            {d.running && <button type="button" className="link" onClick={() => download(d.name)}>Stop</button>}</p>)}</div>}
      </>}
      {where === "own" && <label><span>Address</span><input value={f.address} placeholder="http://10.0.0.5:8000/v1" autoComplete="off" onChange={(e) => put({ address: e.target.value })} />
        <small className="muted">A server in your network that answers like OpenAI, such as vLLM or LM Studio. Text does not leave your network.</small></label>}
      {where === "online" && <>
        <label><span>Service</span><select value={service} onChange={(e) => setService(e.target.value)}>{Object.entries(SERVICES).map(([k, x]) => <option key={k} value={k}>{x.title}</option>)}</select></label>
        {service === "other" && <label><span>Address</span><input value={f.address} placeholder="https://…/v1" autoComplete="off" onChange={(e) => put({ address: e.target.value })} /></label>}</>}
      {where !== "ollama" && <>
        <label><span>Model</span><input value={f.model} placeholder={where === "own" ? "As the server calls it" : s.example} autoCapitalize="none" autoComplete="off" onChange={(e) => put({ model: e.target.value })} /></label>
        <label><span>Key{where === "own" ? ", if the server asks for one" : ""}</span><input type="password" autoComplete="new-password" value={f.token} onChange={(e) => put({ token: e.target.value })} />
          <small className="muted">It is kept encrypted and never shown again.</small></label></>}
      <label><span>Name in the app</span><input value={f.alias} maxLength={80} placeholder={f.model.split("/").pop() || "Same as the model"} autoComplete="off" onChange={(e) => put({ alias: e.target.value })} /></label>
      {onlyFor && <label className="check"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /><span>Only for {onlyFor}</span></label>}
      {where === "online" && <p className="small muted">Texts of a project are sent there only when the project allows online models. The owner of the key pays.</p>}
      {error && <p className="field__error" role="alert">{error}</p>}
      <div className="row-actions"><button type="button" className="secondary" disabled={busy || !ready} onClick={go}>{busy ? "Trying it…" : where === "ollama" ? "Add this model" : "Try and add"}</button>
        <button type="button" className="link" disabled={busy} onClick={onClose}>Cancel</button></div>
    </div>
  );
}
