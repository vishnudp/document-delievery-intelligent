import { useState, type ReactNode } from "react";

/** Run an action, show its error or a short note, and reload afterwards. */
export function useAct(reload?: () => Promise<unknown> | void) {
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function act<T>(f: () => Promise<T>, done?: string | ((r: T) => string)): Promise<T | undefined> {
    setBusy(true); setProblem(null); setNote(null);
    try {
      const r = await f();
      if (done) setNote(typeof done === "function" ? done(r) : done);
      if (reload) await reload();
      return r;
    } catch (e) { setProblem((e as Error).message); return undefined; } finally { setBusy(false); }
  }
  const banner: ReactNode = <>{problem && <div className="notice notice--error" role="alert">{problem}</div>}{note && <div className="notice notice--ok" role="status">{note}</div>}</>;
  return { act, busy, banner, setProblem, setNote };
}

export const confirmThen = (text: string, f: () => void) => { if (window.confirm(text)) f(); };

export function fileToBase64(file: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => fail(new Error("The file could not be read."));
    r.readAsDataURL(file);
  });
}

export function fileToText(file: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => fail(new Error("The file could not be read."));
    r.readAsText(file);
  });
}

/** Download a file from the API with the same identity header the app uses. */
export async function download(url: string, name: string, user: string) {
  const res = await fetch(url, { headers: { "X-User": user } });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function Off({ title, module, can, onSettings }: { title: string; module: string; can: Set<string>; onSettings: () => void }) {
  return (
    <section className="panel">
      <h2>{title} is off for this project</h2>
      <p className="muted">Switch on the module in Settings (setting <code>module.{module}.enabled</code>).</p>
      {can.has("delivery_configure") && <button type="button" className="primary" onClick={onSettings}>Open the settings</button>}
    </section>
  );
}

export const HEALTH: Record<string, string> = { green: "pill--ok", amber: "pill--warn", red: "pill--bad", grey: "" };

/** The title of a scope change in the register, in words: "Sprint 3 scope: 2 added, 1 removed". */
export function scopeTitle(period: string, added: number, removed: number): string {
  const parts = [added ? `${added} added` : "", removed ? `${removed} removed` : ""].filter(Boolean);
  return `${period} scope: ${parts.join(", ") || "no change"}`;
}

/** A decision title; scope changes proposed before titles were in words ("Scope of Sprint 3: +2 / −1") are shown in words too. */
export function decisionTitle(title: string): string {
  const m = title.match(/^Scope of (.+): \+(\d+) \/ −(\d+)$/);
  return m ? scopeTitle(m[1], Number(m[2]), Number(m[3])) : title;
}
