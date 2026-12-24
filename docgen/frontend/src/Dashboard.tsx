import { SECTIONS, type Section } from "./sections";
import { openAssistant } from "./assistant/open";
import { HomeFigures } from "./HomeFigures";
import { ForMe } from "./MyWork";
import { GettingStarted } from "./GettingStarted";
import { CompactToggle, useCompact } from "./compact";

/**
 * The first page after logging in: one card per part of the platform, with the way in and the way to create a project.
 * The parts come from sections.ts, so a new part shows up here without changing this page.
 */
export function Dashboard({ name, organisation, counts, canCreate, onOpen, onCreate }: {
  name: string;
  organisation: string;
  /** Projects of each part that this person can open. */
  counts: Partial<Record<Section["key"], number>>;
  canCreate: boolean;
  onOpen: (s: Section) => void;
  /** One project for both parts: plan and deliver it, then document it. */
  onCreate: () => void;
}) {
  const parts = SECTIONS.filter((s) => s.switchable && s.home);
  const [compact, setCompact] = useCompact();
  return (
    <main className={`main${compact ? " is-compact" : ""}`}>
      <header className="hero hero--home panel__head library-page__head">
        <div>
          <h1>Welcome{name ? `, ${name}` : ""}</h1>
          <p className="lede">{organisation ? `${organisation}: ` : ""}a project is defined in Requirement Intelligence (BRD, PRD, FRS), planned and delivered in Delivery Intelligence, then what was built is documented and published by the Documentation Pipeline. All three work on the same projects.</p>
        </div>
        <div className="hero__actions">
          <CompactToggle on={compact} set={setCompact} />
          {canCreate && <button type="button" className="primary" onClick={onCreate}>Create project</button>}
        </div>
      </header>
      <GettingStarted />
      <ForMe />
      <h2 className="home-parts__title">Parts of the platform</h2>
      <ul className="help-cards dash-cards">
        {parts.map((s, i) => (
          <li key={s.key} className={`help-card help-card--${s.key} dash-card`}>
            <span className="help-card__icon" aria-hidden="true" />
            <p className="dash-card__step">Step {i + 1} · {s.stage}</p>
            <h2>{s.title}</h2>
            <p className="muted">{s.blurb}</p>
            <p className="dash-card__count"><strong>{counts[s.key] ?? 0}</strong> {counts[s.key] === 1 ? "project" : "projects"}</p>
            <div className="help-card__links">
              <a className="btn btn--primary" href={`#${s.home === "delivery-home" ? "delivery" : s.home === "requirements-home" ? "requirements" : "projects"}`} onClick={(e) => { if (e.ctrlKey || e.metaKey || e.button === 1) return; e.preventDefault(); onOpen(s); }}>Open {s.title}</a>
            </div>
          </li>
        ))}
        <li className="help-card help-card--assistant dash-card">
          <span className="help-card__icon" aria-hidden="true" />
          <h2>Assistant</h2>
          <p className="muted">{SECTIONS.find((s) => s.key === "assistant")?.blurb}</p>
          <div className="help-card__links">
            <button type="button" className="primary dash-card__ask" onClick={openAssistant}>Ask the assistant</button>
          </div>
        </li>
        <li className="help-card help-card--platform dash-card">
          <span className="help-card__icon" aria-hidden="true" />
          <h2>Help centre</h2>
          <p className="muted">The guides of every part, with steps and pictures.</p>
          <div className="help-card__links"><a className="btn btn--primary dash-card__help" href="#help">Open the help centre</a></div>
        </li>
      </ul>
      <HomeFigures />
    </main>
  );
}
