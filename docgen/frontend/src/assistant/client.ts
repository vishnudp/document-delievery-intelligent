import { currentUser, request } from "../api";

export type Source = { title: string; link: string; kind: string; ask?: string | null };
export type Card = { kind: "propose" | "do" | "open"; action?: string; title: string; summary?: string; link?: string; status?: string; needs?: string; risk?: string;
  decision_number?: number; decision_status?: string; project_id?: string };
export type Msg = { id: string; role: "user" | "assistant"; text: string; outcome: string; intent: string | null; scope: { project_id?: string | null };
  data: { rows?: Record<string, unknown>[]; columns?: string[]; sources?: Source[]; as_of?: string | null; definition?: string; limitations?: string[];
    confidence?: string | null; untrusted?: boolean;
    choices?: { label: string; ask: string }[]; drill?: Record<string, string>; next?: string[]; parts?: Part[] }; card: Card | null; model: string | null; at: string | null; tokens?: { in: number; out: number } | null; ref?: string | null };
export type Part = { title: string; intent: string; outcome: string; text: string; rows?: Record<string, unknown>[]; columns?: string[]; sources?: Source[];
  definition?: string; limitations?: string[]; as_of?: string | null; untrusted?: boolean; drill?: Record<string, string> };
export type Conv = { id: string; title: string; project_id: string | null; created_at: string; last_at: string };
export type Style = "standard" | "executive" | "vendor";
export type State = { on: boolean; why?: string; actions?: string; suggestions: string[]; style?: Style; style_by_role?: Style;
  capabilities: { key: string; title: string; area: string; kind: string; available: boolean; why: string | null }[] };
export type Setting = { key: string; title: string; kind: string; group: string; choices: string[]; help: string; value: unknown; origin: string;
  set_here: boolean; locked_here: boolean; locked_above: string | null; effective?: unknown; effective_from?: string; narrow_only?: boolean; minimum: number | null; maximum: number | null };

const json = (body: unknown) => ({ body: JSON.stringify(body) });
const qs = (o: Record<string, string | undefined | null>) => {
  const p = Object.entries(o).filter(([, v]) => v);
  return p.length ? "?" + p.map(([k, v]) => `${k}=${encodeURIComponent(v as string)}`).join("&") : "";
};

export const as = {
  publicState: () => request<{ on: boolean; suggestions: string[] }>("/api/assistant/public/state"),
  askPublic: (text: string) => request<{ outcome: string; text: string; sources?: Source[] }>("/api/assistant/public/messages", { method: "POST", ...json({ text }) }),
  state: (projectId: string | null, page: string, style?: Style | "") => request<State>(`/api/assistant/state${qs({ project_id: projectId, page, style })}`),
  conversations: (q = "") => request<{ conversations: Conv[] }>(`/api/assistant/conversations${qs({ q })}`),
  newConversation: () => request<Conv>("/api/assistant/conversations", { method: "POST", ...json({}) }),
  rename: (id: string, title: string) => request<Conv>(`/api/assistant/conversations/${id}`, { method: "PATCH", ...json({ title }) }),
  remove: (id: string) => request<void>(`/api/assistant/conversations/${id}`, { method: "DELETE" }),
  messages: (id: string) => request<{ conversation: Conv; messages: Msg[] }>(`/api/assistant/conversations/${id}/messages`),
  send: (id: string, text: string, page: Record<string, string | null>, style?: Style | "") => request<Msg>(`/api/assistant/conversations/${id}/messages`, { method: "POST", ...json({ text, page, style: style || null }) }),
  exportUrl: (id: string, format: "md" | "json") => `/api/assistant/conversations/${id}/export?format=${format}`,
  confirm: (mid: string, note = "") => request<{ card: Card; message: Msg }>(`/api/assistant/messages/${mid}/confirm`, { method: "POST", ...json({ note }) }),
  feedback: (mid: string, rating: string, note = "") => request<{ ok: boolean }>(`/api/assistant/messages/${mid}/feedback`, { method: "POST", ...json({ rating, note }) }),
  // administration
  orgConfig: (level: string, scopeId?: string) => request<{ settings: Setting[] }>(`/api/organisation/assistant/config${qs({ level, scope_id: scopeId })}`),
  setOrgConfig: (key: string, value: unknown, locked: boolean, level: string, scopeId?: string) =>
    request<{ settings: Setting[] }>(`/api/organisation/assistant/config/${key}${qs({ level, scope_id: scopeId })}`, { method: "PUT", ...json({ value, locked }) }),
  users: () => request<{ users: { user: string; enabled: boolean; read_only: boolean; note: string; set_by: string }[] }>("/api/organisation/assistant/users"),
  setUser: (b: { user: string; enabled: boolean; read_only: boolean; note?: string }) => request<unknown>("/api/organisation/assistant/users", { method: "PUT", ...json(b) }),
  simulate: (b: { project_id: string; role?: string; user?: string }) => request<{ who: string; project: string; on: boolean; why?: string; actions?: string;
    capabilities: { key: string; title: string; area: string; kind: string; classification: string; available: boolean; why: string | null; can_change: boolean }[] }>(
    "/api/organisation/assistant/simulate", { method: "POST", ...json(b) }),
  usage: (days = 30) => request<{ answers: number; people: number; avg_latency_ms: number; by_outcome: Record<string, number>; by_capability: { capability: string; answers: number }[];
    by_day: { day: string; answers: number }[]; feedback: Record<string, number>; tool_calls: Record<string, number>;
    tokens?: { in: number; out: number; cost_usd: number; by_model: { model: string; answers: number; tokens_in: number; tokens_out: number; cost_usd: number; priced: boolean }[];
      recent: { at: string; capability: string; model: string; tokens_in: number; tokens_out: number; ms: number }[] };
    load?: Record<string, string | number>; embeddings?: { model: string; available: boolean; cached: number; calls: number; last_error: string | null; stored?: number | null } }>(`/api/organisation/assistant/usage?days=${days}`),
  audit: (f: { user?: string; capability?: string; outcome?: string }) => request<{ calls: { at: string; user: string; capability: string; outcome: string; reason: string; project: string; ms: number }[] }>(
    `/api/organisation/assistant/audit${qs(f)}`),
  catalogue: () => request<{ capabilities: { key: string; title: string; area: string; module: string | null; permission: string | null; classification: string; kind: string; visitor: boolean }[];
    roles: string[] }>("/api/organisation/assistant/catalogue"),
};

/** Where the person is: read from the address. A hint for the assistant, never a right. */
export function pageOf(): { project_id: string | null; page: string; vertical: string } {
  const parts = window.location.hash.slice(1).split("/");
  const ws = parts[0]?.match(/^ws-([0-9a-f-]{36})$/)?.[1] ?? null;
  const rest = ws ? parts.slice(1) : parts;
  const page = rest.filter(Boolean).slice(0, 2).join("/") || (ws ? "pipeline" : "projects");
  return { project_id: ws, page, vertical: page.startsWith("delivery") ? "delivery" : page.startsWith("docs") ? "docs" : "pipeline" };
}

/** Ask with a streamed answer (server-sent events): `onStep` while it works, `onText` as the checked text arrives. Falls back to the
 * plain request when streaming is not possible before anything arrived. */
export async function sendStream(id: string, text: string, page: Record<string, string | null>, onStep: (s: string) => void, onText: (t: string) => void,
  style?: Style | ""): Promise<Msg> {
  let res: Response;
  try {
    res = await fetch(`/api/assistant/conversations/${id}/messages/stream`, { method: "POST", headers: { "Content-Type": "application/json", "X-User": currentUser() },
      body: JSON.stringify({ text, page, style: style || null }) });
  } catch {
    return as.send(id, text, page, style);
  }
  if (!res.ok || !res.body) {
    if (res.status === 404 || res.status === 405) return as.send(id, text, page, style);
    let message = `Request failed (${res.status})`;
    try { const b = await res.json(); if (typeof b.detail === "string") message = b.detail; } catch { /* keep */ }
    throw new Error(message);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "", shown = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let cut: number;
    while ((cut = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, cut); buf = buf.slice(cut + 2);
      const kind = /^event: (.*)$/m.exec(block)?.[1];
      const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? "{}");
      if (kind === "step") onStep(data.text);
      else if (kind === "delta") { shown += data.text; onText(shown); }
      else if (kind === "error") throw new Error(data.detail);
      else if (kind === "done") return data as Msg;
    }
  }
  throw new Error("The answer was cut off. Open the conversation again to see it.");
}
