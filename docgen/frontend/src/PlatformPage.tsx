import { useEffect, useState, type ReactNode } from "react";
import { matches, SearchBox } from "./components/Listing";
import { DeliveryPlatform } from "./delivery/DeliveryAdmin";
import { api } from "./api";
import { AddModel } from "./components/AddModel";
import { FaceFields, faceOf, sendLogo, type Face } from "./components/OrganisationFace";
import { lookAt } from "./components/TopBar";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { useLoad } from "./components/useLoad";
import { count } from "./format";
import { useMe } from "./me";
import { LIMITS } from "./OrganisationPage";
import type { AddedModel, Limits, Platform, PlatformOrganisation } from "./types";

const day = (s: string | null) => (s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "Never");
const HINT: Record<string, string> = { tokens_month: "What models read and write. Reached: no more requests until next month.", steps_at_once: "Further steps wait for their turn." };

export const PLATFORM_TABS: [string, string][] = [["organisations", "Organisations"], ["models", "Models"], ["admins", "Administrators"], ["delivery", "Delivery plans"]];

/** Every organisation on this installation. For administrators of the platform, who see figures here and no content. */
export function PlatformPage({ tab = "organisations" }: { tab?: string }) {
  const { me, reload: reloadMe } = useMe();
  const { data, error, reload } = useLoad(api.platform, []);
  const [adding, setAdding] = useState(false);
  const [addingAdmin, setAddingAdmin] = useState(false);
  const [changing, setChanging] = useState<PlatformOrganisation | null>(null);
  const [person, setPerson] = useState<PlatformOrganisation | null>(null);
  const [pausing, setPausing] = useState<PlatformOrganisation | null>(null);
  const [deleting, setDeleting] = useState<PlatformOrganisation | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const after = async () => { await Promise.all([reload(), reloadMe()]); };
  const act = async (fn: () => Promise<unknown>) => { setProblem(null); try { await fn(); await after(); } catch (e) { setProblem((e as Error).message); } };
  return (
    <main className="main">
      <header className="hero hero--platform panel__head library-page__head">
        <div><h1>{PLATFORM_TABS.find(([k]) => k === tab)?.[1]}</h1><p className="lede">{tab === "models" ? "Every model on this installation. You release them to each organisation." : tab === "admins" ? "Who runs the platform." : tab === "delivery" ? "Plans of Delivery Intelligence, and what each organisation may use." : "The organisations that use this installation. Each has its own projects, people and connections, and sees nothing of the others."}</p></div>
        {tab === "organisations" && <button type="button" className="primary" onClick={() => setAdding(true)}>Add organisation</button>}
        {tab === "admins" && data?.sign_in && <button type="button" className="primary" onClick={() => setAddingAdmin(true)}>Add administrator</button>}
      </header>
      {(error || problem) && <div className="notice notice--error" role="alert">{problem ?? error}</div>}
      {tab === "delivery" && <DeliveryPlatform />}
      {tab === "organisations" && data && data.database === "sqlite" && data.organisations.length > 1 && <p className="notice small">The database is SQLite, one file that allows one writer at a time. For several organisations at work at the same time, move to PostgreSQL. See Help, Deployment.</p>}
      {tab === "organisations" && data && <div className="table-wrap"><table className="platform-table">
        <thead><tr><th>Organisation</th><th>Administrators</th><th>Projects</th><th>People</th><th>Tokens this month</th><th>Last step</th><th /></tr></thead>
        <tbody>{data.organisations.map((o) => (
          <tr key={o.id}>
            <td>{o.logo && <img className="platform-table__logo" src={o.logo} alt="" />}<strong>{o.name}</strong>{o.status === "paused" && <> <span className="chip-static">Paused</span></>}<br /><span className="small muted">{o.uses_server ? "Runs the server" : `Since ${day(o.created_at)}`}</span></td>
            <td>{o.admins.map((a) => a.display_name).join(", ") || <span className="bad">{data.sign_in ? "None" : "–"}</span>}</td>
            <td>{of(o.used.projects, o.limits.projects)}</td><td>{of(o.used.people, o.limits.people)}</td><td>{of(o.used.tokens_month, o.limits.tokens_month)}</td><td>{day(o.last_step_at)}</td>
            <td><span className="row-actions">
              {o.status === "active" && me.organisations.some((x) => x.id === o.id) && <button type="button" className="link" aria-label={`Open ${o.name}`} onClick={() => { if (o.id === me.organisation?.id) window.location.hash = "projects"; else void lookAt(o.id); }}>Open</button>}
              <button type="button" className="link" aria-label={`Edit ${o.name}`} onClick={() => setChanging(o)}>Edit</button>
              {data.sign_in && <button type="button" className="link" aria-label={`Add a person to ${o.name}`} onClick={() => setPerson(o)}>Add person</button>}
              {!o.uses_server && (o.status === "paused" ? <button type="button" className="link" aria-label={`Resume ${o.name}`} onClick={() => act(() => api.changeOrganisation(o.id, { status: "active" }))}>Resume</button>
                : <button type="button" className="link" aria-label={`Pause ${o.name}`} onClick={() => setPausing(o)}>Pause</button>)}
              {!o.uses_server && <button type="button" className="link bad" aria-label={`Delete ${o.name}`} onClick={() => setDeleting(o)}>Delete</button>}
            </span></td></tr>))}</tbody>
      </table></div>}
      {tab === "models" && data && <Models organisations={data.organisations} onChanged={reload} />}
      {tab === "admins" && data && !data.sign_in && <p className="notice small">This app runs without sign-in, so everybody who opens it is administrator of the platform.</p>}
      {tab === "admins" && data?.sign_in && <Admins data={data} act={act} adding={addingAdmin} onAdding={setAddingAdmin} />}
      {adding && data && <Add data={data} onClose={() => setAdding(false)} onDone={after} />}
      {changing && data && <Change org={changing} data={data} onClose={() => setChanging(null)} onDone={after} />}
      {person && <AddPerson org={person} onClose={() => setPerson(null)} onDone={after} />}
      {pausing && <ConfirmDialog title={`Pause ${pausing.name}?`} confirm="Pause" working="Pausing…" onClose={() => setPausing(null)} onConfirm={async () => { await api.changeOrganisation(pausing.id, { status: "paused" }); await after(); }}>
        <p className="small">Its people can sign in but open nothing, and scheduled checks stop. A step that is running now finishes. Its public documentation stays online. Nothing is deleted, and you can resume it at any time.</p></ConfirmDialog>}
      {deleting && <ConfirmDialog title={`Delete ${deleting.name}?`} confirm="Delete" blocked={deleting.used.projects > 0} onClose={() => setDeleting(null)} onConfirm={async () => { await api.deleteOrganisation(deleting.id); await after(); }}>
        <p className="small">{deleting.used.projects > 0 ? `It still has ${deleting.used.projects} project${deleting.used.projects === 1 ? "" : "s"}. Its own administrators delete them first. To stop its use now, pause it.` : "Its connections and saved tokens are deleted. The accounts of its people stay, without an organisation. This cannot be undone."}</p></ConfirmDialog>}
    </main>
  );
}

const of = (n: number, most: number | null) => <>{count(n)}{most !== null && <span className={n >= most ? "small bad" : "small muted"}> of {count(most)}</span>}</>;

function LimitFields({ limits, onChange }: { limits: Limits; onChange: (l: Limits) => void }) {
  return <fieldset className="platform-fields"><legend>Limits</legend>
    {LIMITS.map(([k, title]) => <label key={k}><span>{title}</span><input inputMode="numeric" placeholder="No limit" value={limits[k] ?? ""} onChange={(e) => { const v = e.target.value.replace(/\D/g, ""); onChange({ ...limits, [k]: v ? Number(v) : null }); }} />
      {HINT[k] && <small className="muted">{HINT[k]}</small>}</label>)}</fieldset>;
}

function ModelFields({ org, models, onChange }: { org?: PlatformOrganisation; models: string[]; onChange: (m: string[]) => void }) {
  const { data, error, reload } = useLoad(api.platformModels, []);
  const [adding, setAdding] = useState(false);
  const own = org ? data?.added.filter((m) => m.tenant_id === org.id) ?? [] : [];
  return <fieldset><legend>Models it may use</legend>
    {error && <p className="field__error">{error}</p>}
    {data?.models.map((m) => <label key={m.alias} className="check"><input type="checkbox" checked={models.includes(m.alias)} onChange={() => onChange(models.includes(m.alias) ? models.filter((x) => x !== m.alias) : [...models, m.alias])} />
      <span>{m.alias} <span className="small muted">{m.model !== m.alias && `${m.model}, `}{m.locality === "local" ? (m.installed === false ? "not installed on this server" : "text stays here") : "online"}</span></span></label>)}
    {own.map((m) => <label key={m.id} className="check"><input type="checkbox" checked disabled /><span>{m.alias} <span className="small muted">only for this organisation{m.locality === "online" && ", online"}</span></span></label>)}
    {adding && data ? <AddModel server={data} reload={reload} onlyFor={org?.name} save={(m, only) => api.addPlatformModel(m, only && org ? org.id : null)} onClose={() => setAdding(false)}
      onDone={async (m, only) => { await reload(); if (!only) onChange([...models, m.alias]); }} />
      : <button type="button" className="link add-model__open" disabled={!data} onClick={() => setAdding(true)}>Add another model</button>}
  </fieldset>;
}

/** The models that were added in the app. Those of the file llm_config.yaml are changed there. */
function Models({ organisations, onChanged }: { organisations: PlatformOrganisation[]; onChanged: () => Promise<unknown> }) {
  const { data, error, reload } = useLoad(api.platformModels, []);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<AddedModel | null>(null);
  const after = async () => { await Promise.all([reload(), onChanged()]); };
  const [failed, setFailed] = useState<string | null>(null);
  const download = async (name: string) => { try { setFailed(null); await api.downloadModel(name); await reload(); setAdding(true); } catch (e) { setFailed((e as Error).message); } };
  const file = data?.models.filter((m) => !data.added.some((a) => a.alias === m.alias)) ?? [];
  return (
    <>
      <p className="small muted">What you add here can be released to each organisation: Organisations, Edit. An organisation can also add an online service with its own key.</p>
      {(error ?? failed) && <div className="notice notice--error" role="alert">{error ?? failed}</div>}
      {data && <div className="table-wrap"><table>
        <thead><tr><th>Name</th><th>Model</th><th>Runs</th><th>For</th><th /></tr></thead>
        <tbody>
          {data.added.map((m) => <tr key={m.id}><td>{m.alias}</td><td>{m.model}</td><td>{m.kind === "ollama" ? "On this server" : m.kind === "own" ? `On our server ${m.address}` : `Online: ${m.address.replace(/^https:\/\//, "").split("/")[0]}`}</td>
            <td>{m.tenant_id ? organisations.find((o) => o.id === m.tenant_id)?.name : "Every organisation you choose"}</td>
            <td><button type="button" className="link bad" aria-label={`Remove ${m.alias}`} onClick={() => setRemoving(m)}>Remove</button></td></tr>)}
          {file.map((m) => <tr key={m.alias}><td>{m.alias}</td><td>{m.model}</td><td>{m.locality === "local" ? "On this server" : "Online"}{m.installed === false && <><span className="small bad"> Not installed</span> <button type="button" className="link" aria-label={`Download ${m.model}`} disabled={data.downloads.some((d) => d.running)} onClick={() => download(m.model)}>Download</button></>}</td><td>Every organisation you choose</td><td><span className="small muted">From the settings of the server</span></td></tr>)}
        </tbody></table></div>}
      {adding && data ? <div className="connection add-model__panel"><AddModel server={data} reload={reload} save={(m) => api.addPlatformModel(m, null)} onDone={after} onClose={() => setAdding(false)} /></div>
        : <p><button type="button" className="secondary" disabled={!data} onClick={() => setAdding(true)}>Add model</button></p>}
      {removing && <ConfirmDialog title={`Remove ${removing.alias}?`} confirm="Remove" working="Removing…" onClose={() => setRemoving(null)} onConfirm={async () => { await api.removePlatformModel(removing.id); await after(); }}>
        <p className="small">Projects that chose it go back to the automatic choice. A step that runs now finishes with it.{removing.kind === "ollama" && " The model stays installed in Ollama."}{removing.has_key && " Its saved key is deleted."}</p></ConfirmDialog>}
    </>
  );
}

const NO_LIMITS: Limits = { projects: null, people: null, tokens_month: null, steps_at_once: null };

function PersonFields({ who, set, known }: { who: { user: string; display_name: string; password: string }; set: (w: { user: string; display_name: string; password: string }) => void; known: boolean }) {
  return <>
    <label><span>User name</span><input autoComplete="off" autoCapitalize="none" value={who.user} onChange={(e) => set({ ...who, user: e.target.value.trim() })} /></label>
    {!known && <><label><span>Display name</span><input autoComplete="off" value={who.display_name} onChange={(e) => set({ ...who, display_name: e.target.value })} /></label>
      <label><span>First password</span><input type="password" autoComplete="new-password" placeholder="At least 10 characters" value={who.password} onChange={(e) => set({ ...who, password: e.target.value })} /></label></>}
  </>;
}

const NOBODY = { user: "", display_name: "", password: "" };
const ready = (w: typeof NOBODY, known: boolean) => w.user.length >= 2 && (known || w.password.length >= 10);
const sent = (w: typeof NOBODY, known: boolean) => (known ? { user: w.user } : w);

function Add({ data, onClose, onDone }: { data: Platform; onClose: () => void; onDone: () => Promise<unknown> }) {
  const [face, setFace] = useState<Face>({ name: "", address: "", logo: null });
  const first = data.organisations.length === 1 ? data.organisations[0] : null;
  const [who, setWho] = useState(NOBODY);
  const [known, setKnown] = useState(false);
  const [limits, setLimits] = useState(NO_LIMITS);
  const [models, setModels] = useState(data.models.filter((m) => m.locality === "local").map((m) => m.alias));
  return (
    <ConfirmDialog title="Add an organisation" confirm="Add organisation" working="Adding…" safe wide onClose={onClose} blocked={face.name.trim().length < 2 || (data.sign_in && !ready(who, known))}
      onConfirm={async () => {
        const o = await api.addOrganisation({ name: face.name, ...(face.address ? { address: face.address } : {}), admin: data.sign_in ? sent(who, known) : null, limits, models });
        try { await sendLogo(face.logo, o.id); } catch (e) { await onDone(); throw new Error(`${o.name} was added, but without the logo: ${(e as Error).message} Close this window and add the logo with Edit.`); }
        await onDone();
      }}>
      <div className="platform-form">
        <fieldset className="platform-fields"><legend>Organisation</legend><FaceFields face={face} onChange={setFace} now={null} base={new URL(data.organisations[0]?.public_base ?? "/public/", window.location.origin).href} /></fieldset>
        {data.sign_in && <fieldset className="platform-fields"><legend>First administrator</legend>
          <label className="check"><input type="checkbox" checked={known} onChange={(e) => setKnown(e.target.checked)} /><span>This person has an account already</span></label>
          <PersonFields who={who} set={setWho} known={known} /></fieldset>}
        <LimitFields limits={limits} onChange={setLimits} />
        <ModelFields models={models} onChange={setModels} />
      </div>
      {first && <p className="notice small">From the second organisation on, public links name the organisation and the project: {new URL(`${first.public_base}${first.address}/`, window.location.origin).href}project/. Public pages of {first.name} move there at once, and their present links lead to the new place.</p>}
      <p className="small muted">It starts empty and without connections. Its administrator signs in, connects Jira and GitHub under Organisation, and adds people and projects.</p>
    </ConfirmDialog>
  );
}

/** For the administrator of the platform, from the organisation's own Limits and models: its limits and the models it may use. */
export function ChangeLimits({ orgId, onClose, onDone }: { orgId: string; onClose: () => void; onDone: () => Promise<unknown> }) {
  const { data, error } = useLoad(api.platform, []);
  const org = data?.organisations.find((o) => o.id === orgId);
  const [limits, setLimits] = useState<Limits | null>(null);
  const [models, setModels] = useState<string[] | null>(null);
  useEffect(() => { if (org && !limits) { setLimits(org.limits); setModels(org.models ?? data!.models.map((m) => m.alias)); } }, [org]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <ConfirmDialog title={`Limits and models${org ? ` of ${org.name}` : ""}`} confirm="Save" working="Saving…" safe wide blocked={!limits || !models} onClose={onClose}
      onConfirm={async () => { await api.changeOrganisation(orgId, { limits: limits!, models: models! }); await onDone(); }}>
      {error && <p className="field__error">{error}</p>}
      {limits && models && <div className="platform-form">
        <LimitFields limits={limits} onChange={setLimits} />
        <ModelFields org={org} models={models} onChange={setModels} />
      </div>}
      <p className="small muted">Empty means no limit. A project that chose a model taken away here goes back to the automatic choice.</p>
    </ConfirmDialog>
  );
}

function Change({ org, data, onClose, onDone }: { org: PlatformOrganisation; data: Platform; onClose: () => void; onDone: () => Promise<unknown> }) {
  const [face, setFace] = useState(faceOf(org));
  const [limits, setLimits] = useState(org.limits);
  const [models, setModels] = useState(org.models ?? data.models.map((m) => m.alias));
  return (
    <ConfirmDialog title={`Edit ${org.name}`} confirm="Save" working="Saving…" safe wide blocked={face.name.trim().length < 2 || !face.address} onClose={onClose}
      onConfirm={async () => { await api.changeOrganisation(org.id, { name: face.name, ...(face.address !== org.address ? { address: face.address } : {}), limits, models }); await sendLogo(face.logo, org.id); await onDone(); }}>
      <div className="platform-form">
        <fieldset className="platform-fields"><legend>Organisation</legend><FaceFields face={face} onChange={setFace} now={org} base={new URL(org.public_base, window.location.origin).href} /></fieldset>
        <LimitFields limits={limits} onChange={setLimits} />
        <ModelFields org={org} models={models} onChange={setModels} />
      </div>
      <p className="small muted">It counts from the next step on.</p>
    </ConfirmDialog>
  );
}

function AddPerson({ org, onClose, onDone }: { org: PlatformOrganisation; onClose: () => void; onDone: () => Promise<unknown> }) {
  const [who, setWho] = useState(NOBODY);
  const [known, setKnown] = useState(true);
  const [admin, setAdmin] = useState(false);
  return (
    <ConfirmDialog title={`Add a person to ${org.name}`} confirm="Add" working="Adding…" safe onClose={onClose} blocked={!ready(who, known)} onConfirm={async () => { await api.addPerson(org.id, { ...sent(who, known), is_admin: admin }); await onDone(); }}>
      <div className="platform-form"><fieldset className="platform-fields"><legend className="sr-only">Person</legend>
        <label className="check"><input type="checkbox" checked={known} onChange={(e) => setKnown(e.target.checked)} /><span>This person has an account already</span></label>
        <PersonFields who={who} set={setWho} known={known} />
        <label className="check"><input type="checkbox" checked={admin} onChange={(e) => setAdmin(e.target.checked)} /><span>Administrator of {org.name}</span></label></fieldset></div>
      <p className="small muted">The administrators of {org.name} see in their activity who was added and by whom, also when you add yourself.</p>
    </ConfirmDialog>
  );
}

function Admins({ data, act, adding, onAdding }: { data: Platform; act: (fn: () => Promise<unknown>) => Promise<void>; adding: boolean; onAdding: (on: boolean) => void }) {
  const { me } = useMe();
  const [q, setQ] = useState("");
  const [removing, setRemoving] = useState<Platform["admins"][number] | null>(null);
  // the organisations each person administers too, and people the platform knows, to choose from
  const orgsOf = (user: string) => data.organisations.filter((o) => o.admins.some((a) => a.user === user)).map((o) => o.name);
  const known = [...new Map(data.organisations.flatMap((o) => o.admins).map((a) => [a.user, a])).values()].filter((a) => !data.admins.some((x) => x.user === a.user));
  const found = data.admins.filter((a) => matches(q, a.display_name, a.user, orgsOf(a.user).join(" ")));
  return (
    <>
      <p className="small muted">Administrators of the platform add, limit and pause organisations, and release models to them. That alone opens no project:
        to work in an organisation, a person is also added to it.</p>
      {data.admins.length > 5 && <SearchBox value={q} onChange={setQ} label="Search administrators" placeholder="Search by name, user name or organisation" found={found.length} total={data.admins.length} />}
      <div className="table-wrap"><table className="platform-table">
        <thead><tr><th>Name</th><th>User name</th><th>Can sign in</th><th>Also administers</th><th /></tr></thead>
        <tbody>{found.map((a) => <tr key={a.user}>
          <td><strong>{a.display_name}</strong>{a.user === me.user && <span className="chip-static"> You</span>}</td>
          <td>{a.user}</td>
          <td>{a.active ? <span className="chip-static chip-static--on">Yes</span> : <span className="chip-static">No</span>}</td>
          <td className="small">{orgsOf(a.user).join(", ") || <span className="muted">No organisation</span>}</td>
          <td>{a.user !== me.user ? <button type="button" className="link bad" aria-label={`Remove ${a.display_name}`} onClick={() => setRemoving(a)}>Remove</button>
            : <span className="small muted" title="Another administrator can remove you">–</span>}</td>
        </tr>)}</tbody>
      </table></div>
      {data.admins.length === 1 && <p className="notice small">There is one administrator of the platform. Add a second one, so the platform can still be run when this account is not available.</p>}
      {adding && <AddAdmin known={known} onClose={() => onAdding(false)} onDone={async (user) => { await act(() => api.setPlatformAdmin(user, true)); }} />}
      {removing && <ConfirmDialog title={`Remove ${removing.display_name} as administrator of the platform?`} confirm="Remove" working="Removing…" onClose={() => setRemoving(null)}
        onConfirm={async () => { await act(() => api.setPlatformAdmin(removing.user, false)); }}>
        <p className="small">The account stays, with its roles in organisations and projects. It can no longer add, limit or pause organisations.</p>
      </ConfirmDialog>}
    </>
  );
}

function AddAdmin({ known, onClose, onDone }: { known: { user: string; display_name: string }[]; onClose: () => void; onDone: (user: string) => Promise<void> }) {
  const [user, setUser] = useState("");
  return (
    <ConfirmDialog title="Add an administrator of the platform" confirm="Add administrator" working="Adding…" safe blocked={user.trim().length < 2} onClose={onClose} onConfirm={() => onDone(user.trim())}>
      <label className="field"><span>User name of an account</span>
        <input autoFocus list="platform-admin-known" autoComplete="off" autoCapitalize="none" value={user} onChange={(e) => setUser(e.target.value)} placeholder="e.g. priya.sharma" />
        <datalist id="platform-admin-known">{known.map((a) => <option key={a.user} value={a.user}>{a.display_name}</option>)}</datalist></label>
      {known.length > 0 && <p className="small muted">Administrators of organisations: {known.slice(0, 8).map((a) => <button key={a.user} type="button" className="link" onClick={() => setUser(a.user)}>{a.display_name}</button>).reduce<ReactNode[]>((all, b, i) => (i ? [...all, ", ", b] : [b]), [])}</p>}
      <p className="small muted">The account must exist already. Create it under Organisation, People, or with Add person on an organisation.</p>
    </ConfirmDialog>
  );
}
