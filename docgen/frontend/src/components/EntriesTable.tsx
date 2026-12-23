import { useMemo, useState } from "react";
import type { ImportEntry } from "../types";
import { ReadFrom } from "./ReadFrom";

type Filter = "all" | "ready" | "needs_review" | "not_a_feature" | "excluded";

const STATUS_TEXT = { ready: "Ready", needs_review: "Needs review", not_a_feature: "Not a feature" } as const;
const KIND_TEXT: Record<ImportEntry["kind"], string> = {
  name_and_key: "Name and key",
  jira_key: "Jira key",
  name: "Name only",
  unsupported_url: "Other link",
  invalid: "Unreadable",
};

interface Props {
  entries: ImportEntry[];
  /** When given, rows get include checkboxes. */
  onToggle?: (ids: string[], included: boolean) => void;
  /** When given, each row says where its documents come from. */
  readFrom?: { tools: string; onChange: (ids: string[], filesOnly: boolean) => void };
  busy?: boolean;
  limit?: number;
}

export function EntriesTable({ entries, onToggle, readFrom, busy, limit = 400 }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");

  const counts = useMemo(() => ({
    all: entries.length,
    ready: entries.filter((e) => e.status === "ready").length,
    needs_review: entries.filter((e) => e.status === "needs_review").length,
    not_a_feature: entries.filter((e) => e.status === "not_a_feature").length,
    excluded: entries.filter((e) => !e.included && e.status !== "not_a_feature").length,
  }), [entries]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((e) => {
      if (filter === "excluded" ? e.included || e.status === "not_a_feature" : filter !== "all" && e.status !== filter) return false;
      if (!q) return true;
      return [e.name, e.jira_key, ...e.aliases, ...e.raw_values].some((v) => v?.toLowerCase().includes(q));
    });
  }, [entries, filter, query]);

  const toggleable = shown.filter((e) => e.status !== "not_a_feature" && e.id);
  const allOn = toggleable.length > 0 && toggleable.every((e) => e.included);

  const tabs: [Filter, string][] = [
    ["all", "All"], ["ready", "Ready"], ["needs_review", "Needs review"], ["not_a_feature", "Not a feature"],
    ...(onToggle ? [["excluded", "Excluded"] as [Filter, string]] : []),
  ];

  return (
    <div className="entries">
      <div className="entries__bar">
        <div className="seg" role="tablist" aria-label="Filter entries">
          {tabs.map(([f, label]) => (
            <button key={f} type="button" role="tab" aria-selected={filter === f}
              className={filter === f ? "is-on" : ""} onClick={() => setFilter(f)}>
              {label} <span className="seg__n">{counts[f]}</span>
            </button>
          ))}
        </div>
        <label className="sr-only" htmlFor="entry-search">Search entries</label>
        <input id="entry-search" className="entries__search" placeholder="Search names or keys" value={query}
          onChange={(e) => setQuery(e.target.value)} />
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {onToggle && (
                <th className="col-check">
                  <input type="checkbox" aria-label="Include all shown features" checked={allOn}
                    disabled={busy || toggleable.length === 0}
                    onChange={() => onToggle(toggleable.map((e) => e.id!), !allOn)} />
                </th>
              )}
              <th>Feature</th>
              <th>Jira key</th>
              {readFrom && <th>Documents</th>}
              <th>Found as</th>
              <th>Line</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, limit).map((e) => (
              <tr key={e.position} className={`st-${e.status} ${e.included ? "" : "is-excluded"}`}>
                {onToggle && (
                  <td className="col-check">
                    <input type="checkbox" checked={e.included} disabled={busy || e.status === "not_a_feature" || !e.id}
                      aria-label={`Include ${e.name ?? e.jira_key ?? e.raw_values[0]}`}
                      onChange={() => onToggle([e.id!], !e.included)} />
                  </td>
                )}
                <td>
                  <span className="entry__name">{e.name ?? (e.jira_key ? <span className="muted">Name comes from Jira in step 3</span> : e.raw_values[0])}</span>
                  {e.aliases.length > 0 && <span className="muted small"> also written as {e.aliases.join(", ")}</span>}
                  {e.merged_count > 0 && <span className="pill">{e.merged_count + 1} lines merged</span>}
                  {e.notes.map((n, i) => <p key={i} className="entry__note">{n}</p>)}
                </td>
                <td>
                  {e.jira_key ? (e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.jira_key}</a> : e.jira_key) : "–"}
                </td>
                {readFrom && <td className="col-read">{e.status !== "not_a_feature" && e.id && <ReadFrom label={e.name ?? e.jira_key ?? ""} filesOnly={!!e.files_only} tools={readFrom.tools} busy={!!busy} onChange={(v) => readFrom.onChange([e.id!], v)} />}</td>}
                <td>{KIND_TEXT[e.kind]}{e.sources.includes("browse") ? ", from Jira" : ""}</td>
                <td>{e.lines.length ? e.lines.join(", ") : "–"}</td>
                <td><span className={`status status--${e.status}`}>{STATUS_TEXT[e.status]}</span></td>
              </tr>
            ))}
            {shown.length === 0 && (
              <tr><td colSpan={5 + (onToggle ? 1 : 0) + (readFrom ? 1 : 0)} className="muted">Nothing matches this filter.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {shown.length > limit && <p className="muted small">Showing the first {limit} of {shown.length}. Use search to narrow the list.</p>}
    </div>
  );
}
