import { useEffect, useState } from "react";
import { di, type MyWork as MyWorkData } from "./delivery/client";
import { WaitingForMe } from "./WaitingForMe";
import "./homeExtras.css";

const SHOWN = 5;
const STATUS: Record<string, string> = { todo: "To do", in_progress: "In progress", in_review: "In review", qa: "In QA", uat: "In UAT", blocked: "Blocked" };

/** My work: the open items assigned to this person, blocked and running-sprint items first. */
function MyWorkPanel({ data }: { data: MyWorkData }) {
  const [all, setAll] = useState(false);
  const items = all ? data.items : data.items.slice(0, SHOWN);
  return (
    <section className="wfm wfm--work" aria-labelledby="mywork-title">
      <div className="wfm__head">
        <h2 id="mywork-title">My work <span className={`wfm__count${data.count ? " is-some is-work" : ""}`}>{data.count}</span></h2>
        <span className="muted small">Assigned to you, not done yet: blocked and running-sprint items first</span>
      </div>
      {!data.count ? <p className="muted small wfm__none">Nothing is assigned to you. Items assigned to you in Delivery Intelligence appear here.</p> : (
        <ul className="wfm__list">
          {items.map((i) => (
            <li key={`${i.project_id}-${i.key}`} className="wfm__item">
              <span className={`wfm__status wfm__status--${i.status}`}>{STATUS[i.status] ?? i.status}</span>
              <span className="wfm__text">
                <a href={i.href} className="wfm__title">{i.key} · {i.title}</a>
                <span className="muted small">{i.project}{i.sprint ? ` · ${i.sprint}${i.running ? " (running)" : ""}` : ""}{i.remaining_hours != null ? ` · ${i.remaining_hours} h left` : ""}</span>
              </span>
              {i.overdue ? <span className="wfm__risk">overdue</span> : <span />}
              <span className="muted small wfm__since">{i.due_on ? `due ${i.due_on}` : ""}</span>
              <a href={i.href} className="btn small wfm__go">Open</a>
            </li>
          ))}
        </ul>
      )}
      {data.count > SHOWN && <button type="button" className="link small" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${data.count}`}</button>}
    </section>
  );
}

/**
 * What Home shows first for this person (start page per role): people who approve see Waiting for me first, people who do the work see
 * My work first. My work is left out for an approver with nothing assigned.
 */
export function ForMe() {
  const [work, setWork] = useState<MyWorkData | null>(null);
  useEffect(() => { di.myWork().then(setWork).catch(() => setWork({ count: 0, items: [], lead: "approvals" })); }, []);
  if (!work) return null;
  const mine = work.count || work.lead === "work" ? <MyWorkPanel data={work} /> : null;
  return work.lead === "work" ? <>{mine}<WaitingForMe /></> : <><WaitingForMe />{mine}</>;
}
