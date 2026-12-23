import { SECTIONS } from "./sections";

/** Every part of the platform with its own help. New parts appear here from sections.ts. */
export function HelpCentre({ isPlatformAdmin }: { isPlatformAdmin: boolean }) {
  return (
    <main className="main">
      <header className="hero hero--help panel__head">
        <h1>Help centre</h1>
        <p className="lede">Each part of the platform has its own guide. Help at the top always opens the guide of the part you are in.</p>
      </header>
      <ul className="help-cards">
        {[...SECTIONS].sort((a, b) => Number(b.key === "platform") - Number(a.key === "platform")).map((s) => {
          const pages = s.help.filter((h) => !h.platformAdmin || isPlatformAdmin);
          return (
            <li key={s.key} className={`help-card help-card--${s.key}`}>
              <span className="help-card__icon" aria-hidden="true" />
              <h2>{s.title}</h2>
              <p className="muted">{s.blurb}</p>
              <div className="help-card__links">
                {pages.map((h, i) => <a key={h.page} className={i === 0 ? "btn btn--primary" : "btn"} href={`#${h.page}`}>{h.title}</a>)}
              </div>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
