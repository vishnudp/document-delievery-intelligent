import { useEffect, useState } from "react";
import { Term } from "./glossary";
import { di, type WaitingItem, type Waiting } from "./delivery/client";
import "./homeExtras.css";

const PART_CLASS: Record<string, string> = {
  "Requirement Intelligence": "wfm__part--req", "Delivery Intelligence": "wfm__part--del", "Documentation Pipeline": "wfm__part--doc",
};
const SHOWN = 5;

/** "3 days ago", "today": how long it has waited. */
function ago(iso: string | null): string {
  if (!iso) return "";
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  return days <= 0 ? "today" : days === 1 ? "1 day ago" : `${days} days ago`;
}

/**
 * Waiting for me, on Home: every approval across the three parts that this person may give (run steps waiting for review,
 * Delivery decisions, documentation update proposals), the oldest first, each a link to the page that decides it.
 */
export function WaitingForMe() {
  const [data, setData] = useState<Waiting | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => { di.waiting().then(setData).catch(() => setData({ count: 0, by_part: {}, items: [] })); }, []);
  if (!data) return null;
  const items: WaitingItem[] = all ? data.items : data.items.slice(0, SHOWN);
  return (
    <section className="wfm" aria-labelledby="wfm-title">
      <div className="wfm__head">
        <h2 id="wfm-title"><Term k="waiting">Waiting for me</Term> <span className={`wfm__count${data.count ? " is-some" : ""}`}>{data.count}</span></h2>
        <span className="wfm__parts">{Object.entries(data.by_part).map(([part, n]) =>
          <span key={part} className={`wfm__part ${PART_CLASS[part] ?? ""}`}>{n} · {part}</span>)}</span>
      </div>
      {!data.count ? <p className="muted small wfm__none">✓ Nothing waits for your approval. New approvals for your roles appear here.</p> : (
        <ul className="wfm__list">
          {items.map((i, k) => (
            <li key={k} className="wfm__item">
              <span className={`wfm__part ${PART_CLASS[i.part] ?? ""}`}>{i.part.replace(" Intelligence", "").replace("Documentation Pipeline", "Documentation")}</span>
              <span className="wfm__text">
                <a href={i.href} className="wfm__title">{i.title}</a>
                <span className="muted small">{i.project} · {i.detail}</span>
              </span>
              {i.risk && ["high", "critical"].includes(i.risk) && <span className="wfm__risk">{i.risk}</span>}
              <span className="muted small wfm__since">{ago(i.since)}</span>
              <a href={i.href} className="btn small wfm__go">Open</a>
            </li>
          ))}
        </ul>
      )}
      {data.count > SHOWN && <button type="button" className="link small" onClick={() => setAll(!all)}>
        {all ? "Show fewer" : `Show all ${data.count}`}</button>}
    </section>
  );
}
