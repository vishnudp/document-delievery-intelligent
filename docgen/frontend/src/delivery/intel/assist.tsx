import { useEffect, useState, type ComponentType } from "react";
import { currentUser, request, send } from "../../api";
import { download, useAct } from "../common";

/*
 * C. Development assistance (backend/app/delivery/intel/eng_assist.py), shown under the insight story_brief:
 *   - the brief as a context file for coding assistants (GitHub Copilot, Cursor, Claude Code), rule-based, without secrets;
 *   - a draft by a LOCAL model (approach, code, tests, explanation), shown read-only. The draft is never stored, committed, pushed,
 *     put in a pull request or merged: the developer owns the implementation and the merge.
 */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
type Task = "approach" | "code" | "tests" | "explain";
type Brief = { scope: { item?: string }; options: { item_key?: { value: string; label: string }[] };
  sections: { key: string; rows: { kind?: string; what?: string; source?: string }[] }[] };
type Draft = { draft: string; model: string; local: boolean; written_by_model: boolean; label: string; warnings: string[]; task: Task; item: string };

const base = (ws: string) => `/api/projects/${ws}/delivery`;
const TASKS: { value: Task; label: string }[] = [
  { value: "approach", label: "Implementation approach" }, { value: "code", label: "Code suggestion" },
  { value: "tests", label: "Unit tests" }, { value: "explain", label: "Explain the existing code" },
];

function StoryAssist({ ws, can }: Props) {
  const [key, setKey] = useState("");
  const [stories, setStories] = useState<{ value: string; label: string }[]>([]);
  const [files, setFiles] = useState<string[]>([]);
  const [task, setTask] = useState<Task>("approach");
  const [path, setPath] = useState("");
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const { act, banner, busy, setProblem } = useAct();

  const load = async (item: string) => {
    const q = item ? `?item_key=${encodeURIComponent(item)}` : "";
    const r = await act(() => request<Brief>(`${base(ws)}/insights/story_brief${q}`));
    if (!r) return;
    if (!item && r.scope.item) setKey(r.scope.item);
    if (r.options.item_key) setStories(r.options.item_key);
    const code = r.sections.find((s) => s.key === "code")?.rows ?? [];
    setFiles(code.filter((x) => x.kind === "file" && x.what).map((x) => x.what as string));
    setPath("");
  };
  useEffect(() => { void load(""); }, [ws]); // eslint-disable-line react-hooks/exhaustive-deps

  const story = key.trim();
  const getContext = () => act(() => download(`${base(ws)}/assist/${encodeURIComponent(story)}/context.md`, `${story.toLowerCase()}-context.md`, currentUser()),
    "Saved. Put it where the file's header says for your tool; it holds no secrets.");
  const ask = async () => {
    setDraft(null);
    if (note.length > 2000) { setProblem("The note can have at most 2,000 characters."); return; }
    const r = await act(() => request<Draft>(`${base(ws)}/assist/${encodeURIComponent(story)}/draft`,
      send("POST", { task, ...(path ? { path } : {}), ...(note.trim() ? { note } : {}) })));
    if (r) setDraft(r);
  };

  return (
    <section className="ins-records">
      <h3>Work on a story with a coding assistant</h3>
      <p className="muted small">The brief above is made by rules from the records and the approved documents. Take it to GitHub Copilot, Cursor or
        Claude Code as a context file, or ask the local model for a draft. Only a local model is used. A draft is for you to check: the platform never
        commits, pushes, opens a pull request or merges; you own the implementation and the merge.</p>
      {banner}
      <div className="ins-controls">
        <label>Story
          <input type="text" list="assist-stories" value={key} placeholder="e.g. DDMD-12" onChange={(e) => setKey(e.target.value)}
            onBlur={() => { if (story) void load(story); }} />
          <datalist id="assist-stories">{stories.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</datalist>
        </label>
        <button type="button" className="btn btn--ghost" disabled={busy || !story} onClick={() => void getContext()}>
          Download context file (Copilot, Cursor, Claude Code)</button>
      </div>
      {can.has("delivery_work") ? <>
        <h4>Draft with the local model</h4>
        <div className="ins-controls">
          <label>Task
            <select value={task} onChange={(e) => setTask(e.target.value as Task)}>
              {TASKS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
          </label>
          <label>File (optional)
            <select value={path} onChange={(e) => setPath(e.target.value)}>
              <option value="">No file: the brief only</option>
              {files.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
          </label>
          <label>Note (optional)
            <input type="text" maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What should the draft focus on?" />
          </label>
          <button type="button" className="btn" disabled={busy || !story} onClick={() => void ask()}>Draft with the local model</button>
        </div>
        {draft && <div className="ins-draft">
          <p className="notice notice--warn" role="note"><strong>Written by a local model — a draft for you to check; nothing is committed or merged.</strong>
            {" "}Model: {draft.model}. Story {draft.item}, task {draft.task}.</p>
          {draft.warnings.map((w) => <p key={w} className="muted small">{w}</p>)}
          <pre className="ins-draft__text" aria-label="Draft written by a local model" style={{ whiteSpace: "pre-wrap", maxHeight: "32rem", overflow: "auto" }}>{draft.draft}</pre>
        </div>}
      </> : <p className="muted small">Drafts by the local model need the permission to work on delivery. The context file can be downloaded by anyone who can see the project.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { story_brief: StoryAssist };
