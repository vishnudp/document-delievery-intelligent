import { useState, type FormEvent } from "react";
import { api } from "./api";
import { PublicBar } from "./PublicBar";

/** Shown to somebody who is not signed in. */
export function SignIn({ noAccounts, onDone }: { /** Nobody has an account yet. */ noAccounts?: boolean; onDone: () => Promise<unknown> }) {
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function go(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { await api.signIn(user.trim(), password); await onDone(); } catch (err) { setError((err as Error).message); setBusy(false); }
  }
  const form = (
    <form className="landing__login" onSubmit={go}>
      <h2>Log in</h2>
      <p className="small muted">Use the account your administrator gave you.</p>
      {noAccounts && <p className="notice notice--warn small">Nobody has an account yet. Create the first administrator on the server, in the backend folder: <code>python -m app.create_admin NAME</code></p>}
      <div className="field"><label htmlFor="si-user">User name</label>
        <input id="si-user" autoFocus autoComplete="username" autoCapitalize="none" value={user} onChange={(e) => setUser(e.target.value)} /></div>
      <div className="field"><label htmlFor="si-pass">Password</label>
        <input id="si-pass" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
      {error && <p className="field__error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy || !user.trim() || !password}>{busy ? "Logging in…" : "Log in"}</button>
      <p className="small muted">An administrator creates accounts and resets passwords. The public docs site needs no account.</p>
    </form>
  );
  return (<>
    <PublicBar page="login" />
    <main className="landing">
      <section className="landing__hero">
        <div className="landing__intro">
          <p className="landing__kicker">Agile delivery and documentation</p>
          <h1>Deliver on plan, and document every feature as it ships</h1>
          <p className="landing__lede">One workspace for delivery teams: plans, estimates, sprints and releases in <b>Delivery Intelligence</b>, and approved
            user guides, technical documents and a docs site from Jira, Confluence and code in the <b>Documentation Pipeline</b>. An <b>Assistant</b> answers questions about both.</p>
          <div className="landing__cta">
            <a className="btn btn--primary" href="#si-user" onClick={(e) => { e.preventDefault(); document.getElementById("si-user")?.focus(); }}>Log in to start</a>
            <a className="btn" href="/public/">Read the docs site</a>
          </div>
          <ul className="landing__trust">
            <li className="landing__trust--local">Local AI models only: no project data leaves the server</li>
            <li className="landing__trust--people">People approve: nothing is published or changed without a decision</li>
            <li className="landing__trust--roles">Roles decide what each person sees and does</li>
          </ul>
        </div>
        {form}
      </section>

      <section className="landing__parts" aria-label="The parts of the platform">
        <article className="landing__part landing__part--delivery">
          <span className="landing__icon" aria-hidden="true" />
          <h2>Delivery Intelligence</h2>
          <p>Quarters, sprints, epics and stories with t-shirt and effort estimates, the history of each estimate, quality gates, releases, meetings and the decisions that wait for people.</p>
          <ul><li>Plan and estimate</li><li>Track work, risks and deviation</li><li>Approve releases and changes</li></ul>
          <a href="#delivery-guide">How it works →</a>
        </article>
        <article className="landing__part landing__part--docs">
          <span className="landing__icon" aria-hidden="true" />
          <h2>Documentation Pipeline</h2>
          <p>Reads the features from Jira and Confluence, checks the code, drafts the documents with a local model, and publishes them on a docs site after review.</p>
          <ul><li>Sources to drafts in steps</li><li>Review gates before publishing</li><li>Versions on a public docs site</li></ul>
          <a href="#guide">How it works →</a>
        </article>
        <article className="landing__part landing__part--assistant">
          <span className="landing__icon" aria-hidden="true" />
          <h2>Assistant</h2>
          <p>Ask in plain words, such as the status of a project, the deployment guide of the last sprint or the link to a feature's documents. Answers come from the records your role may see.</p>
          <ul><li>One assistant for every part</li><li>Sources with each answer</li><li>Visitors can ask about the platform</li></ul>
          <a href="#assistant-guide">How it works →</a>
        </article>
      </section>

      <section className="landing__flow" aria-label="How the work flows">
        <h2>From plan to published documents</h2>
        <ol>
          <li><b>Plan</b><span>Quarters, sprints and estimates</span></li>
          <li><b>Deliver</b><span>Work, quality and releases</span></li>
          <li><b>Document</b><span>Drafts from Jira, Confluence and code</span></li>
          <li><b>Approve</b><span>People review every step</span></li>
          <li><b>Publish</b><span>The docs site, by version</span></li>
        </ol>
      </section>

      <footer className="landing__foot small muted"><a href="#overview">Platform overview</a> · <a href="#about">What it can do</a></footer>
    </main>
  </>);
}
